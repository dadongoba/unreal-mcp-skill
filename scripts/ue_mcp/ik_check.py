"""Compare one component-space IK goal with an isolated UE reference-pose solve."""
import math
import re

from .asset_refresh import APP, ASSET, asset_session

IK = "IKRigEditor.IKRigToolset"
EVAL = "IKRigEditor.IKRetargetEvaluationToolset"


def vector(values):
    if (not isinstance(values, list) or len(values) != 3 or
            any(type(v) not in (int, float) or not -1e12 <= v <= 1e12 for v in values)):
        raise ValueError("Expected three finite coordinates in centimeters")
    return values


def translations(pose):
    if not isinstance(pose, dict):
        raise ValueError("Missing IK pose")
    names, transforms = pose.get("boneNames"), pose.get("worldSpacePoses")
    if not isinstance(names, list) or not names or not isinstance(transforms, list) or len(names) != len(transforms):
        raise ValueError("Missing or misaligned IK transforms")
    result = {}
    for name, transform in zip(names, transforms):
        location = transform.get("translation") if isinstance(transform, dict) else None
        if (not isinstance(name, str) or not name or name.casefold() in result
                or not isinstance(location, dict)):
            raise ValueError("Invalid bone name or transform")
        result[name.casefold()] = vector([location.get(k) for k in "xyz"])
    return result


def evaluate(read, package, goal, target_cm, anchors=None, tolerance_cm=0.1):
    """No asset edits, goal setters, saving, PIE transitions or viewport interaction."""
    if not isinstance(package, str) or not re.fullmatch(r"/[\w-]+(?:/[\w-]+)+", package):
        raise ValueError("Supply an IK Rig package path without an object suffix")
    target = vector(target_cm)
    anchors = [] if anchors is None else anchors
    if (not isinstance(anchors, list) or len(anchors) > 16
            or any(not isinstance(v, str) or not v.strip() or len(v) > 128 for v in [goal, *anchors])
            or len(set(v.casefold() for v in anchors)) != len(anchors)):
        raise ValueError("Supply a goal name and at most 16 distinct anchor bones")
    if type(tolerance_cm) not in (float, int) or not 0 < tolerance_cm <= 1e6:
        raise ValueError("Use a positive, finite tolerance in centimeters")

    rig = {"refPath": package + "." + package.rsplit("/", 1)[-1]}

    def guard():
        if read(APP, "IsPIERunning", {}) is not False:
            raise ValueError("Stop PIE before IK evaluation")
        if read(ASSET, "IsDirty", {"assetPath": package}) is not False:
            raise ValueError("IK Rig is dirty or its state is unknown. Keep unsaved edits intact")

    def query(name, **args):
        return read(IK, name, dict(iKRig=rig, **args))

    def solve(goals):
        guard()
        return translations(read(EVAL, "SolveIKRig", {"iKRig": rig, "inputPose": {}, "goals": goals}))

    guard()
    validation = query("ValidateIKRig")
    if not isinstance(validation, dict) or validation.get("bIsValid") is not True or validation.get("errors"):
        raise ValueError("IK Rig validation failed. Inspect ValidateIKRig before solving")
    bone = query("GetBoneForGoal", goalName=goal)
    if not isinstance(bone, str) or not bone or bone.casefold() == "none":
        raise ValueError("Goal has no bound bone")
    count = query("GetNumSolvers")
    if type(count) is not int or not 1 <= count <= 64:
        raise ValueError("Expected 1–64 IK solvers")
    solvers = [i for i in range(count) if query("IsGoalConnectedToSolver", goalName=goal, solverIndex=i) is True
               and query("GetSolverEnabled", solverIndex=i) is True]
    if not solvers:
        raise ValueError("Goal is not connected to an enabled solver")
    start = solve([])
    key = bone.casefold()
    if key not in start or any(a.casefold() not in start or a.casefold() == key for a in anchors):
        raise ValueError("Check the bound bone and anchor names against the rig skeleton")
    solved = solve([dict(name=goal, boneName=bone, positionSpace="Component",
                         position=dict(zip("xyz", target)), positionAlpha=1, rotationAlpha=0)])
    reset = solve([])
    guard()
    if (start.keys() != solved.keys() or start.keys() != reset.keys()
            or query("GetBoneForGoal", goalName=goal) != bone):
        raise ValueError("Skeleton or goal binding changed during evaluation")
    drift = {name: math.dist(start[name.casefold()], solved[name.casefold()]) for name in anchors}
    repeat = max(math.dist(start[k], reset[k]) for k in start)
    error = math.dist(solved[key], target)
    movement = math.dist(start[key], solved[key])
    failures = []
    if error > tolerance_cm:
        failures.append("target_missed")
    if any(value > tolerance_cm for value in drift.values()):
        failures.append("anchor_moved")
    if repeat > tolerance_cm:
        failures.append("baseline_changed")
    small = min(movement, math.dist(start[key], target)) <= tolerance_cm
    status = "failed" if failures else "inconclusive" if small else "passed"
    return dict(status=status, failures=failures, package=package, goal=goal, bone=bone,
                solver_indices=solvers, bone_count=len(start), tolerance_cm=tolerance_cm,
                initial_cm=start[key], target_cm=target, solved_cm=solved[key],
                target_error_cm=error, movement_cm=movement, anchor_drift_cm=drift,
                repeat_max_cm=repeat, warnings=validation.get("warnings", []))


def ik_check(store, instance, task_id, **args):
    with asset_session(store, instance, task_id, timeout=30) as (read, *_):
        return evaluate(read, **args)
