# Materials and rendering | 材质与渲染

Identify the affected scope: a surface, multiple materials, particles, the
camera image, or a project's rendering budget. Inspect the existing
materials, assignments and target platform before changing scope.

| Intended result | Start with |
|---|---|
| Static color, roughness or texture variation | Material Instance Constant with the existing parameterized parent. Check affected children before editing the parent graph. |
| One object reacts at runtime | Material Instance Dynamic. Update and reuse that object's instance. |
| Rain or wetness changes many surfaces | Material Parameter Collection for shared values. Keep per-object variation independent. |
| Smoke, trails or spawned elements | Niagara for emission and simulation; materials for appearance. |
| Grading, exposure or screen effects | Built-in camera or Post Process Volume settings at the intended scope. Use a post-process material for effects those settings cannot express. |
| Lighting, geometry, or frame-time targets | Diagnose on target hardware in a representative scene. Evaluate Lumen for lighting/reflections and Nanite for supported geometry as the evidence warrants. |

Verify assignment and parameters. For appearance, check a rendered session
with comparable camera and exposure. For performance, compare captures under
the same conditions. For persistence, reopen or read back the saved asset.

**Case:** “下雨后全地图变湿，只有撞到的车会闪。” Use a shared wetness
parameter for participating materials and a per-vehicle runtime parameter
for the flash. Verify which surfaces change and that other cars stay unchanged.

References: [Material instances](https://dev.epicgames.com/documentation/en-us/unreal-engine/instanced-materials-in-unreal-engine),
[Material Parameter Collections](https://dev.epicgames.com/documentation/en-us/unreal-engine/using-material-parameter-collections-in-unreal-engine),
[Post process materials](https://dev.epicgames.com/documentation/unreal-engine/post-process-materials-in-unreal-engine).
