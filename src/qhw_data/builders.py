"""Builder APIs for quantum hardware schemas.

The builders in this module are intentionally thin. They provide a stable
Python API for assembling schema records while keeping the JSON schema as the
source of truth for the final record shape.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Iterable

from .calibration import CALIBRATION_SCHEMA
from .coupling import COUPLING_SCHEMA
from .device import DEVICE_SCHEMA
from .result import RESULT_SCHEMA, TIMESTAMP_FIELDS
from .result import derive_durations, normalize_timestamp
from .serialize import to_json
from .validate import validate_calibration, validate_coupling
from .validate import validate_device, validate_result


class _BaseBuilder:
    def __init__(self, data: dict[str, Any]):
        self._data = data

    def metadata(self, key: str | dict[str, Any], value: Any = None):
        """Add top-level metadata to the record.

        Args:
            key: Either a metadata key string or a dictionary of metadata
                entries to merge into the record.
            value: Metadata value when `key` is a string. Ignored when `key`
                is a dictionary.

        Returns:
            The builder instance for chaining.
        """
        if isinstance(key, dict):
            self._data.setdefault("metadata", {}).update(key)
        else:
            self._data.setdefault("metadata", {})[key] = value
        return self

    def extension(self, namespace: str, value: dict[str, Any]):
        """Add provider or runtime specific extension data.

        Args:
            namespace: Stable namespace for the extension, for example
                `iqm.v1`. Generic consumers should ignore namespaces they do
                not understand.
            value: Extension payload. It must be a dictionary so the extension
                can evolve without changing the core schema.

        Returns:
            The builder instance for chaining.

        Raises:
            ValueError: If `namespace` is empty.
            TypeError: If `value` is not a dictionary.
        """
        if not namespace:
            raise ValueError("extension namespace must not be empty")
        if not isinstance(value, dict):
            raise TypeError("extension value must be a dictionary")
        self._data.setdefault("extensions", {})[namespace] = value
        return self

    def raw_payload(self, payload: Any, *, format: str | None = None):
        """Embed a raw provider payload in the record.

        Args:
            payload: Provider-native payload to preserve. This can be any JSON
                serializable value.
            format: Optional short format identifier, such as
                `iqm-result-json`.

        Returns:
            The builder instance for chaining.

        Notes:
            Embedding raw payloads can make runtime records large. Prefer
            `raw_ref()` when the raw data can be stored as a sibling artifact.
        """
        raw = self._data.setdefault("raw", {})
        raw["included"] = True
        raw["format"] = format
        raw["payload"] = payload
        raw.setdefault("artifacts", [])
        return self

    def raw_ref(self, uri: str, *, name: str | None = None,
                media_type: str | None = None, sha256: str | None = None,
                size_bytes: int | None = None):
        """Reference an external raw artifact.

        Args:
            uri: Artifact location. This may be a file path, object-store URI,
                or any site-defined artifact URI.
            name: Optional display name for the artifact.
            media_type: Optional media type, for example `application/json`.
            sha256: Optional lowercase or uppercase SHA-256 hex digest.
            size_bytes: Optional artifact size in bytes.

        Returns:
            The builder instance for chaining.
        """
        artifact = {
            "name": name,
            "uri": uri,
            "media_type": media_type,
            "sha256": sha256,
            "size_bytes": size_bytes,
        }
        raw = self._data.setdefault("raw", {})
        raw.setdefault("included", False)
        raw.setdefault("format", None)
        raw.setdefault("artifacts", []).append(artifact)
        return self

    def to_json(self, *, indent: int | None = 2) -> str:
        """Build and serialize the record as deterministic JSON.

        Args:
            indent: JSON indentation level. Use `None` for compact JSON.

        Returns:
            A JSON string produced from `build()`.
        """
        return to_json(self.build(), indent=indent)


class HardwareResultBuilder(_BaseBuilder):
    """Build a `qhw-result-v1` execution-result record.

    Args:
        provider: Provider namespace, such as `iqm`, `ibm`, `braket`, or a
            simulator namespace.
        device_id: Logical device identifier used by the caller or site.
        job_status: Initial normalized job status. Use `unknown` when the
            provider-specific status has not been mapped yet.
    """

    def __init__(self, provider: str, device_id: str,
                 *, job_status: str = "unknown"):
        super().__init__({
            "schema": RESULT_SCHEMA,
            "provider": provider,
            "device": {"id": device_id, "provider": provider},
            "job": {"status": job_status},
            "result": {},
            "timing": {"timestamps": {}, "timeline": []},
            "errors": [],
            "extensions": {},
            "raw": {"included": False, "format": None, "artifacts": []},
        })

    def provider(self, name: str):
        """Set the provider namespace.

        Args:
            name: Provider namespace. This updates both the top-level provider
                and the provider field in the device reference.

        Returns:
            The builder instance for chaining.
        """
        self._data["provider"] = name
        self._data.setdefault("device", {})["provider"] = name
        return self

    def device(self, id: str, *, name: str | None = None,
               provider: str | None = None, num_qubits: int | None = None,
               version: str | None = None):
        """Set the device reference for this result.

        Args:
            id: Logical device identifier.
            name: Optional display name.
            provider: Optional provider namespace. If omitted, the existing
                record provider remains unchanged.
            num_qubits: Optional total qubit count for the target device.
            version: Optional provider or backend version string.

        Returns:
            The builder instance for chaining.
        """
        device = {"id": id}
        for key, value in (
            ("name", name),
            ("provider", provider),
            ("num_qubits", num_qubits),
            ("version", version),
        ):
            if value is not None:
                device[key] = value
        self._data["device"] = device
        return self

    def job(self, *, id: str | None = None, status: str | None = None,
            provider_status: str | None = None, submitted_by: str | None = None):
        """Set job identity and status metadata.

        Args:
            id: Provider or runtime job ID.
            status: Normalized status such as `submitted`, `queued`,
                `running`, `completed`, `failed`, or `cancelled`.
            provider_status: Provider-native status string.
            submitted_by: Optional user or service identity that submitted the
                job.

        Returns:
            The builder instance for chaining.
        """
        job = self._data.setdefault("job", {})
        for key, value in (
            ("id", id),
            ("status", status),
            ("provider_status", provider_status),
            ("submitted_by", submitted_by),
        ):
            if value is not None:
                job[key] = value
        return self

    def result(self, *, shots: int | None = None,
               num_circuits: int | None = None,
               counts: dict[str, int] | list[dict[str, int]] | None = None,
               statevector: dict[str, Any] | None = None,
               memory: list[str] | None = None,
               observables: list[dict[str, Any]] | None = None,
               success: bool | None = None):
        """Set execution-result payload fields.

        Args:
            shots: Number of shots requested or executed.
            num_circuits: Number of circuits represented by this result.
            counts: Either a single bitstring-count dictionary or one
                dictionary per circuit.
            statevector: Statevector payload following the schema statevector
                shape.
            memory: Per-shot memory values, usually bitstrings.
            observables: Observable estimates. Each entry should contain at
                least `name` and `value`.
            success: Whether execution completed successfully.

        Returns:
            The builder instance for chaining.
        """
        result = self._data.setdefault("result", {})
        for key, value in (
            ("shots", shots),
            ("num_circuits", num_circuits),
            ("counts", counts),
            ("statevector", statevector),
            ("memory", memory),
            ("observables", observables),
            ("success", success),
        ):
            if value is not None:
                result[key] = value
        return self

    def counts(self, counts: dict[str, int]):
        """Set single-circuit counts.

        Args:
            counts: Mapping from measured bitstring to occurrence count.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("result", {})["counts"] = counts
        return self

    def counts_batch(self, counts: list[dict[str, int]]):
        """Set multi-circuit counts.

        Args:
            counts: List of bitstring-count dictionaries, one per circuit.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("result", {})["counts"] = counts
        return self

    def statevector_complex128(self, *, num_qubits: int,
                               data: Iterable[Iterable[float]],
                               endianness: str | None = "native"):
        """Set an inline complex128 statevector.

        Args:
            num_qubits: Number of qubits represented by the statevector.
            data: Iterable of `[real, imag]` pairs.
            endianness: Endianness convention for amplitude ordering. Use
                `native` when the provider-native convention is preserved.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("result", {})["statevector"] = {
            "format": "complex128-pairs",
            "endianness": endianness,
            "num_qubits": num_qubits,
            "data": [list(pair) for pair in data],
        }
        return self

    def statevector_ref(self, *, num_qubits: int, uri: str,
                        media_type: str | None = None,
                        sha256: str | None = None,
                        size_bytes: int | None = None):
        """Set a statevector artifact reference instead of inline data.

        Args:
            num_qubits: Number of qubits represented by the statevector.
            uri: Artifact location.
            media_type: Optional media type for the artifact.
            sha256: Optional SHA-256 hex digest.
            size_bytes: Optional artifact size in bytes.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("result", {})["statevector"] = {
            "format": "artifact-ref",
            "endianness": None,
            "num_qubits": num_qubits,
            "data": None,
            "artifact": {
                "uri": uri,
                "media_type": media_type,
                "sha256": sha256,
                "size_bytes": size_bytes,
            },
        }
        return self

    def memory(self, memory: list[str]):
        """Set per-shot memory values.

        Args:
            memory: Per-shot measurement results, usually bitstrings.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("result", {})["memory"] = memory
        return self

    def observable(self, name: str, value: float, *,
                   variance: float | None = None):
        """Append an observable estimate.

        Args:
            name: Observable name.
            value: Estimated observable value.
            variance: Optional estimated variance.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("result", {}).setdefault("observables", []).append({
            "name": name,
            "value": value,
            "variance": variance,
        })
        return self

    def success(self, value: bool = True):
        """Set the result success flag.

        Args:
            value: True when execution succeeded, false otherwise.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("result", {})["success"] = value
        return self

    def timestamps(self, **kwargs: str):
        """Set multiple normalized timing timestamps.

        Args:
            **kwargs: Timestamp fields keyed by schema timestamp name. Values
                may be ISO-8601 strings or `datetime` objects.

        Returns:
            The builder instance for chaining.
        """
        for key, value in kwargs.items():
            self.timestamp(key, value)
        return self

    def timestamp(self, name: str, value: Any):
        """Set one timing timestamp.

        Args:
            name: Timestamp field name from `qhw_data.result.TIMESTAMP_FIELDS`.
            value: ISO-8601 string, `datetime`, or `None`.

        Returns:
            The builder instance for chaining.

        Raises:
            ValueError: If `name` is not a known timestamp field.
        """
        if name not in TIMESTAMP_FIELDS:
            raise ValueError(f"unknown timestamp field: {name}")
        self._data.setdefault("timing", {}).setdefault(
            "timestamps", {})[name] = normalize_timestamp(value)
        return self

    def timeline_event(self, name: str, timestamp: Any,
                       *, provider_name: str | None = None,
                       metadata: dict[str, Any] | None = None):
        """Append a provider timeline event.

        Args:
            name: Normalized or provider-native event name.
            timestamp: Event timestamp as an ISO-8601 string or `datetime`.
            provider_name: Optional source component that emitted the event.
            metadata: Optional event-specific metadata.

        Returns:
            The builder instance for chaining.
        """
        event = {
            "name": name,
            "timestamp": normalize_timestamp(timestamp),
        }
        if provider_name is not None:
            event["provider_name"] = provider_name
        if metadata is not None:
            event["metadata"] = metadata
        self._data.setdefault("timing", {}).setdefault(
            "timeline", []).append(event)
        return self

    def timeline(self, events: Iterable[dict[str, Any]]):
        """Replace the timeline with a list of events.

        Args:
            events: Iterable of dictionaries with `name` and `timestamp`.
                Optional keys are `provider_name` and `metadata`.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("timing", {})["timeline"] = []
        for event in events:
            self.timeline_event(
                event["name"],
                event["timestamp"],
                provider_name=event.get("provider_name"),
                metadata=event.get("metadata"),
            )
        return self

    def client_timing(self, *, total_seconds: float | None = None,
                      submit_seconds: float | None = None,
                      wait_seconds: float | None = None,
                      result_fetch_seconds: float | None = None):
        """Set client-side timing measurements.

        Args:
            total_seconds: End-to-end client-observed wall time.
            submit_seconds: Client time spent submitting the request.
            wait_seconds: Client time spent waiting for completion.
            result_fetch_seconds: Client time spent fetching results.

        Returns:
            The builder instance for chaining.

        Notes:
            Provider timeline timestamps remain the preferred source for
            hardware scheduling and execution analysis.
        """
        timing = {}
        for key, value in (
            ("total_seconds", total_seconds),
            ("submit_seconds", submit_seconds),
            ("wait_seconds", wait_seconds),
            ("result_fetch_seconds", result_fetch_seconds),
        ):
            if value is not None:
                timing[key] = value
        self._data.setdefault("timing", {})["client_timing"] = timing
        return self

    def calibration(self, *, id: str | None = None, timestamp: Any = None,
                    valid_from: Any = None, valid_until: Any = None):
        """Set calibration reference metadata for this result.

        Args:
            id: Calibration set identifier used for execution.
            timestamp: Optional calibration timestamp.
            valid_from: Optional calibration validity start timestamp.
            valid_until: Optional calibration validity end timestamp.

        Returns:
            The builder instance for chaining.
        """
        calibration = self._data.setdefault("calibration", {})
        if id is not None:
            calibration["id"] = id
        for key, value in (
            ("timestamp", timestamp),
            ("valid_from", valid_from),
            ("valid_until", valid_until),
        ):
            if value is not None:
                calibration[key] = normalize_timestamp(value)
        return self

    def qubit_quality(self, qubit: str, **properties: Any):
        """Add qubit-level quality summary data.

        Args:
            qubit: Qubit identifier.
            **properties: Provider-normalized quality values such as T1, T2,
                readout fidelity, or error rate.

        Returns:
            The builder instance for chaining.
        """
        summary = self._quality_summary()
        summary.setdefault("qubits", {})[qubit] = properties
        return self

    def gate_quality(self, gate: str, **properties: Any):
        """Add gate-level quality summary data.

        Args:
            gate: Gate name.
            **properties: Quality values that apply to the gate globally.

        Returns:
            The builder instance for chaining.
        """
        summary = self._quality_summary()
        summary.setdefault("gates", {}).setdefault(gate, {}).update(properties)
        return self

    def gate_qubit_quality(self, gate: str, qubit: str, **properties: Any):
        """Add gate quality data for a single-qubit locus.

        Args:
            gate: Gate name.
            qubit: Qubit identifier.
            **properties: Quality values for this gate/qubit pair.

        Returns:
            The builder instance for chaining.
        """
        gate_info = self._quality_summary().setdefault(
            "gates", {}).setdefault(gate, {})
        gate_info.setdefault("qubits", {})[qubit] = properties
        return self

    def gate_coupler_quality(self, gate: str, coupler: str, **properties: Any):
        """Add gate quality data for a coupler or two-qubit locus.

        Args:
            gate: Gate name.
            coupler: Coupler or locus identifier.
            **properties: Quality values for this gate/coupler pair.

        Returns:
            The builder instance for chaining.
        """
        gate_info = self._quality_summary().setdefault(
            "gates", {}).setdefault(gate, {})
        gate_info.setdefault("couplers", {})[coupler] = properties
        return self

    def error(self, message: str, *, code: str | None = None,
              provider_code: str | None = None, recoverable: bool | None = None):
        """Append an execution error.

        Args:
            message: Human-readable error message.
            code: Optional normalized error code.
            provider_code: Optional provider-native error code.
            recoverable: Whether retrying may succeed.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("errors", []).append({
            "code": code,
            "message": message,
            "provider_code": provider_code,
            "recoverable": recoverable,
        })
        return self

    def build(self, *, validate_schema: bool = True) -> dict[str, Any]:
        """Return the result record.

        Args:
            validate_schema: Validate against `qhw-result-v1` before returning.

        Returns:
            A deep-copied schema dictionary. Known durations are derived from
            timestamps immediately before validation.
        """
        data = deepcopy(self._data)
        timestamps = data.setdefault("timing", {}).setdefault("timestamps", {})
        durations = derive_durations(timestamps)
        if durations:
            data["timing"]["durations_seconds"] = durations
        if validate_schema:
            validate_result(data)
        return data

    def _quality_summary(self) -> dict[str, Any]:
        calibration = self._data.setdefault("calibration", {})
        return calibration.setdefault("quality_summary", {})


class HardwareDeviceBuilder(_BaseBuilder):
    """Build a `qhw-device-v1` device identity record.

    Args:
        provider: Provider namespace.
        device_id: Logical device identifier used by the site or runtime.
        num_qubits: Optional total qubit count.
    """

    def __init__(self, provider: str, device_id: str,
                 *, num_qubits: int | None = None):
        device = {"id": device_id}
        if num_qubits is not None:
            device["num_qubits"] = num_qubits
        super().__init__({
            "schema": DEVICE_SCHEMA,
            "provider": provider,
            "device": device,
            "qubits": [],
            "extensions": {},
            "raw": {"included": False, "format": None, "artifacts": []},
        })

    def provider(self, name: str):
        """Set the provider namespace.

        Args:
            name: Provider namespace.

        Returns:
            The builder instance for chaining.
        """
        self._data["provider"] = name
        return self

    def device(self, id: str, *, name: str | None = None,
               version: str | None = None, num_qubits: int | None = None,
               technology: str | None = None,
               provider_device_id: str | None = None):
        """Set device identity fields.

        Args:
            id: Logical device identifier.
            name: Optional display name.
            version: Optional hardware, firmware, or backend version.
            num_qubits: Optional total qubit count.
            technology: Technology family such as `superconducting`,
                `trapped-ion`, `neutral-atom`, `photonic`, or `simulator`.
            provider_device_id: Provider-native device identifier, such as an
                IQM DUT label.

        Returns:
            The builder instance for chaining.
        """
        device = {"id": id}
        for key, value in (
            ("name", name),
            ("version", version),
            ("num_qubits", num_qubits),
            ("technology", technology),
            ("provider_device_id", provider_device_id),
        ):
            if value is not None:
                device[key] = value
        self._data["device"] = device
        return self

    def qubit(self, id: str, *, index: int | None = None,
              status: str | None = None, properties: dict[str, Any] | None = None):
        """Append one qubit entry.

        Args:
            id: Provider or runtime qubit identifier.
            index: Optional zero-based index for stable ordering.
            status: Optional status such as `active`, `inactive`, or
                provider-specific availability state.
            properties: Optional provider-neutral qubit properties.

        Returns:
            The builder instance for chaining.
        """
        qubit = {"id": id}
        for key, value in (
            ("index", index),
            ("status", status),
            ("properties", properties),
        ):
            if value is not None:
                qubit[key] = value
        self._data.setdefault("qubits", []).append(qubit)
        return self

    def qubits(self, ids: Iterable[str]):
        """Append multiple qubits with generated zero-based indexes.

        Args:
            ids: Iterable of qubit identifiers.

        Returns:
            The builder instance for chaining.
        """
        for index, qubit_id in enumerate(ids):
            self.qubit(qubit_id, index=index)
        return self

    def qubit_properties(self, qubit_id: str, **properties: Any):
        """Merge properties into a qubit entry.

        Args:
            qubit_id: Qubit identifier to update. A new qubit entry is created
                if it does not already exist.
            **properties: Property values to merge.

        Returns:
            The builder instance for chaining.
        """
        for qubit in self._data.setdefault("qubits", []):
            if qubit["id"] == qubit_id:
                qubit.setdefault("properties", {}).update(properties)
                return self
        return self.qubit(qubit_id, properties=properties)

    def build(self, *, validate_schema: bool = True) -> dict[str, Any]:
        """Return the device record.

        Args:
            validate_schema: Validate against `qhw-device-v1` before returning.

        Returns:
            A deep-copied schema dictionary.
        """
        data = deepcopy(self._data)
        if validate_schema:
            validate_device(data)
        return data


class HardwareCouplingBuilder(_BaseBuilder):
    """Build a `qhw-coupling-v1` connectivity and operation record.

    Args:
        provider: Provider namespace.
        device_id: Logical device identifier.
        device_name: Optional device display name.
        num_qubits: Optional total qubit count.
        directed: Whether coupling edges are directed.
    """

    def __init__(self, provider: str, device_id: str,
                 *, device_name: str | None = None,
                 num_qubits: int | None = None,
                 directed: bool = False):
        super().__init__({
            "schema": COUPLING_SCHEMA,
            "provider": provider,
            "device": {
                "id": device_id,
                "name": device_name,
                "provider": provider,
                "num_qubits": num_qubits,
            },
            "coupling": {
                "directed": directed,
                "nodes": [],
                "edges": [],
                "source": [],
            },
            "operations": [],
            "extensions": {},
            "raw": {"included": False, "format": None, "artifacts": []},
        })

    def device(self, id: str, *, name: str | None = None,
               provider: str | None = None, num_qubits: int | None = None,
               version: str | None = None):
        """Set the device reference for this coupling graph.

        Args:
            id: Logical device identifier.
            name: Optional display name.
            provider: Optional provider namespace.
            num_qubits: Optional total qubit count.
            version: Optional provider or backend version string.

        Returns:
            The builder instance for chaining.
        """
        device = {"id": id}
        for key, value in (
            ("name", name),
            ("provider", provider),
            ("num_qubits", num_qubits),
            ("version", version),
        ):
            if value is not None:
                device[key] = value
        self._data["device"] = device
        return self

    def nodes(self, nodes: Iterable[str]):
        """Set graph nodes.

        Args:
            nodes: Iterable of qubit identifiers.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("coupling", {})["nodes"] = [
            str(node) for node in nodes
        ]
        return self

    def coupling(self, edges: Iterable[Iterable[str]], *,
                 directed: bool | None = None,
                 nodes: Iterable[str] | None = None,
                 source: Iterable[str] | None = None):
        """Set coupling graph fields.

        Args:
            edges: Iterable of two-item edge iterables. Each edge identifies a
                supported interaction between two qubits.
            directed: Optional override for whether edges are directed.
            nodes: Optional full node list.
            source: Optional list of raw provider fields used to construct the
                graph.

        Returns:
            The builder instance for chaining.
        """
        coupling = self._data.setdefault("coupling", {})
        if directed is not None:
            coupling["directed"] = directed
        if nodes is not None:
            coupling["nodes"] = [str(node) for node in nodes]
        if source is not None:
            coupling["source"] = [str(item) for item in source]
        coupling["edges"] = [list(edge) for edge in edges]
        return self

    def edge(self, source: str, target: str):
        """Append one coupling edge.

        Args:
            source: Source qubit identifier.
            target: Target qubit identifier.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("coupling", {}).setdefault(
            "edges", []).append([source, target])
        return self

    def source(self, *sources: str):
        """Append source-field descriptions for the coupling graph.

        Args:
            *sources: Provider field names or descriptions used to build the
                graph.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("coupling", {}).setdefault(
            "source", []).extend(str(source) for source in sources)
        return self

    def operation(self, name: str, arity: int, *,
                  native_name: str | None = None,
                  parameters: list[str] | None = None,
                  supported_loci: list[list[str]] | None = None):
        """Append a supported operation.

        Args:
            name: Normalized or provider-native operation name.
            arity: Number of qubits the operation acts on.
            native_name: Optional native implementation name.
            parameters: Optional operation parameter names.
            supported_loci: Optional list of supported qubit loci.

        Returns:
            The builder instance for chaining.
        """
        operation = {"name": name, "arity": arity}
        for key, value in (
            ("native_name", native_name),
            ("parameters", parameters),
            ("supported_loci", supported_loci),
        ):
            if value is not None:
                operation[key] = value
        self._data.setdefault("operations", []).append(operation)
        return self

    def operation_locus(self, operation: str, locus: Iterable[str],
                        **properties: Any):
        """Add or update operation data for a specific locus.

        Args:
            operation: Operation name.
            locus: Iterable of qubit identifiers in provider order.
            **properties: Locus-specific metadata such as implementation,
                duration, fidelity, or error rate.

        Returns:
            The builder instance for chaining.
        """
        locus_list = list(locus)
        op = self._find_or_create_operation(operation, len(locus_list))
        key = ",".join(locus_list)
        op.setdefault("properties_by_locus", {})[key] = properties
        op.setdefault("supported_loci", [])
        if locus_list not in op["supported_loci"]:
            op["supported_loci"].append(locus_list)
        return self

    def build(self, *, validate_schema: bool = True) -> dict[str, Any]:
        """Return the coupling record.

        Args:
            validate_schema: Validate against `qhw-coupling-v1` before
                returning.

        Returns:
            A deep-copied schema dictionary.
        """
        data = deepcopy(self._data)
        if validate_schema:
            validate_coupling(data)
        return data

    def _find_or_create_operation(self, name: str, arity: int) -> dict[str, Any]:
        for operation in self._data.setdefault("operations", []):
            if operation["name"] == name:
                return operation
        self.operation(name, arity)
        return self._data["operations"][-1]


class HardwareCalibrationBuilder(_BaseBuilder):
    """Build a `qhw-calibration-v1` calibration and quality record.

    Args:
        provider: Provider namespace.
        device_id: Logical device identifier.
        device_name: Optional device display name.
        num_qubits: Optional total qubit count.
    """

    def __init__(self, provider: str, device_id: str,
                 *, device_name: str | None = None,
                 num_qubits: int | None = None):
        super().__init__({
            "schema": CALIBRATION_SCHEMA,
            "provider": provider,
            "device": {
                "id": device_id,
                "name": device_name,
                "provider": provider,
                "num_qubits": num_qubits,
            },
            "calibration": {
                "summaries": {},
            },
            "extensions": {},
            "raw": {"included": False, "format": None, "artifacts": []},
        })

    def device(self, id: str, *, name: str | None = None,
               provider: str | None = None, num_qubits: int | None = None,
               version: str | None = None):
        """Set the device reference for this calibration record.

        Args:
            id: Logical device identifier.
            name: Optional display name.
            provider: Optional provider namespace.
            num_qubits: Optional total qubit count.
            version: Optional provider or backend version string.

        Returns:
            The builder instance for chaining.
        """
        device = {"id": id}
        for key, value in (
            ("name", name),
            ("provider", provider),
            ("num_qubits", num_qubits),
            ("version", version),
        ):
            if value is not None:
                device[key] = value
        self._data["device"] = device
        return self

    def calibration(self, *, calibration_set_id: str | None = None,
                    quality_metric_set_id: str | None = None,
                    timestamp: Any = None, valid_from: Any = None,
                    valid_until: Any = None, created_at: Any = None,
                    ended_at: Any = None, invalid: bool | None = None,
                    observation_count: int | None = None,
                    quality_metric_count: int | None = None):
        """Set calibration identity and validity metadata.

        Args:
            calibration_set_id: Provider calibration set identifier.
            quality_metric_set_id: Provider quality metric set identifier.
            timestamp: Primary calibration timestamp.
            valid_from: Optional validity start timestamp.
            valid_until: Optional validity end timestamp.
            created_at: Provider creation timestamp.
            ended_at: Provider end timestamp.
            invalid: Whether the calibration set is marked invalid.
            observation_count: Number of provider calibration observations
                summarized by this record.
            quality_metric_count: Number of provider quality metric
                observations summarized by this record.

        Returns:
            The builder instance for chaining.
        """
        calibration = self._data.setdefault("calibration", {})
        for key, value in (
            ("calibration_set_id", calibration_set_id),
            ("quality_metric_set_id", quality_metric_set_id),
            ("invalid", invalid),
            ("observation_count", observation_count),
            ("quality_metric_count", quality_metric_count),
        ):
            if value is not None:
                calibration[key] = value
        for key, value in (
            ("timestamp", timestamp),
            ("valid_from", valid_from),
            ("valid_until", valid_until),
            ("created_at", created_at),
            ("ended_at", ended_at),
        ):
            if value is not None:
                calibration[key] = normalize_timestamp(value)
        return self

    def summaries(self, summaries: dict[str, Any]):
        """Set calibration summary data.

        Args:
            summaries: Provider-neutral or provider-derived summary
                statistics. The schema intentionally leaves this extensible.

        Returns:
            The builder instance for chaining.
        """
        self._data.setdefault("calibration", {})["summaries"] = summaries
        return self

    def build(self, *, validate_schema: bool = True) -> dict[str, Any]:
        """Return the calibration record.

        Args:
            validate_schema: Validate against `qhw-calibration-v1` before
                returning.

        Returns:
            A deep-copied schema dictionary.
        """
        data = deepcopy(self._data)
        if validate_schema:
            validate_calibration(data)
        return data


def new_result(provider: str, device_id: str,
               *, job_status: str = "unknown") -> HardwareResultBuilder:
    """Create a result builder.

    Args:
        provider: Provider namespace.
        device_id: Logical device identifier.
        job_status: Initial normalized job status.

    Returns:
        `HardwareResultBuilder`.
    """
    return HardwareResultBuilder(provider, device_id, job_status=job_status)


def new_device(provider: str, device_id: str,
               *, num_qubits: int | None = None) -> HardwareDeviceBuilder:
    """Create a device builder.

    Args:
        provider: Provider namespace.
        device_id: Logical device identifier.
        num_qubits: Optional total qubit count.

    Returns:
        `HardwareDeviceBuilder`.
    """
    return HardwareDeviceBuilder(provider, device_id, num_qubits=num_qubits)


def new_coupling(provider: str, device_id: str,
                 *, device_name: str | None = None,
                 num_qubits: int | None = None,
                 directed: bool = False) -> HardwareCouplingBuilder:
    """Create a coupling graph builder.

    Args:
        provider: Provider namespace.
        device_id: Logical device identifier.
        device_name: Optional display name.
        num_qubits: Optional total qubit count.
        directed: Whether graph edges are directed.

    Returns:
        `HardwareCouplingBuilder`.
    """
    return HardwareCouplingBuilder(
        provider, device_id, device_name=device_name,
        num_qubits=num_qubits, directed=directed)


def new_calibration(provider: str, device_id: str,
                    *, device_name: str | None = None,
                    num_qubits: int | None = None) -> HardwareCalibrationBuilder:
    """Create a calibration builder.

    Args:
        provider: Provider namespace.
        device_id: Logical device identifier.
        device_name: Optional display name.
        num_qubits: Optional total qubit count.

    Returns:
        `HardwareCalibrationBuilder`.
    """
    return HardwareCalibrationBuilder(
        provider, device_id, device_name=device_name, num_qubits=num_qubits)
