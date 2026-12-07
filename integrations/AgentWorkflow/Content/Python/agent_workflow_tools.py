"""Typed project operations exposed by the optional AgentWorkflow plugin."""
import math

import unreal
from toolset_registry import tool_call


def scalar_parameter(asset_path, parameter):
    assets = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
    instance = assets.load_asset(asset_path)
    if not isinstance(instance, unreal.MaterialInstanceConstant):
        raise ValueError("Expected an existing MaterialInstanceConstant")
    editing = unreal.MaterialEditingLibrary
    if parameter not in {str(name) for name in editing.get_scalar_parameter_names(instance)}:
        raise ValueError(f"Scalar parameter not found: {parameter}")
    return assets, instance, editing


@unreal.uclass()
class AgentMaterialTools(unreal.ToolsetDefinition):
    """Read and update an existing scalar on an explicitly selected material instance."""

    @tool_call
    @staticmethod
    def read_scalar(asset_path: str, parameter: str) -> float:
        """Returns the effective scalar value for the given asset path and parameter."""
        _, instance, editing = scalar_parameter(asset_path, parameter)
        return editing.get_material_instance_scalar_parameter_value(instance, parameter)

    @tool_call
    @staticmethod
    def update_scalar(asset_path: str, parameter: str, expected_value: float,
                      value: float, save: bool) -> dict[str, str]:
        """Updates one existing scalar if its value still matches the observed value.

        Args:
            asset_path: Explicit material instance object path.
            parameter: Existing global scalar parameter name.
            expected_value: Effective value previously read.
            value: Desired finite scalar value.
            save: Save the material instance after readback when true.
        """
        if not all(math.isfinite(number) for number in (expected_value, value)):
            raise ValueError("Scalar values must be finite")
        assets, instance, editing = scalar_parameter(asset_path, parameter)
        before = editing.get_material_instance_scalar_parameter_value(instance, parameter)
        if not math.isclose(before, expected_value, rel_tol=1e-6, abs_tol=1e-6):
            raise ValueError(f"Scalar changed since inspection: {before}")
        changed = not math.isclose(before, value, rel_tol=1e-6, abs_tol=1e-6)
        if changed:
            with unreal.ScopedEditorTransaction("Update material scalar"):
                instance.modify()
                # UE 5.8.4 can return false even when this API applied the value.
                editing.set_material_instance_scalar_parameter_value(instance, parameter, value)
        after = editing.get_material_instance_scalar_parameter_value(instance, parameter)
        if not math.isclose(after, value, rel_tol=1e-6, abs_tol=1e-6):
            raise RuntimeError(f"Scalar readback mismatch: {after}")
        if save and not assets.save_loaded_asset(instance):
            raise RuntimeError("Scalar changed in memory, but saving failed")
        return {"asset": asset_path, "parameter": parameter, "before": str(before), "after": str(after),
                "changed": str(changed).lower(), "saved": str(save).lower()}
