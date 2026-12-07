#include "AgentWorkflowDoor.h"
#include "Components/BoxComponent.h"
#include "Components/SceneComponent.h"
#include "Modules/ModuleManager.h"
#include "ProfilingDebugging/CpuProfilerTrace.h"

IMPLEMENT_MODULE(FDefaultModuleImpl, AgentWorkflow)

AAgentWorkflowDoor::AAgentWorkflowDoor()
{
    PrimaryActorTick.bCanEverTick = true;
    Trigger = CreateDefaultSubobject<UBoxComponent>(TEXT("Trigger"));
    SetRootComponent(Trigger);
    Trigger->SetBoxExtent(FVector(100));
    Trigger->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
    Trigger->SetCollisionObjectType(ECC_WorldDynamic);
    Trigger->SetCollisionResponseToAllChannels(ECR_Overlap);
    Trigger->SetGenerateOverlapEvents(true);
    Trigger->OnComponentBeginOverlap.AddDynamic(this, &AAgentWorkflowDoor::ProbeEntered);
    Trigger->OnComponentEndOverlap.AddDynamic(this, &AAgentWorkflowDoor::ProbeExited);

    Pivot = CreateDefaultSubobject<USceneComponent>(TEXT("Pivot"));
    Pivot->SetupAttachment(Trigger);
}

void AAgentWorkflowDoor::Tick(float DeltaSeconds)
{
    Super::Tick(DeltaSeconds);
    TRACE_CPUPROFILER_EVENT_SCOPE(AgentWorkflowDoorTick);
    const float Yaw = FMath::FInterpConstantTo(GetYaw(), bOpen ? 90.f : 0.f, DeltaSeconds, 180.f);
    Pivot->SetRelativeRotation(FRotator(0, Yaw, 0));
}

float AAgentWorkflowDoor::GetYaw() const
{
    return Pivot->GetRelativeRotation().Yaw;
}

void AAgentWorkflowDoor::ProbeEntered(UPrimitiveComponent*, AActor* Other, UPrimitiveComponent*,
    int32, bool, const FHitResult&)
{
    if (Other && Other->ActorHasTag(TEXT("AgentWorkflowProbe")))
    {
        bOpen = true;
    }
}

void AAgentWorkflowDoor::ProbeExited(UPrimitiveComponent*, AActor* Other, UPrimitiveComponent*, int32)
{
    if (Other && Other->ActorHasTag(TEXT("AgentWorkflowProbe")))
    {
        bOpen = false;
    }
}
