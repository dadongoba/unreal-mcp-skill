#include "AgentWorkflowDoor.h"

#if WITH_DEV_AUTOMATION_TESTS
#include "Components/ShapeComponent.h"
#include "Editor.h"
#include "Engine/TriggerBox.h"
#include "Engine/World.h"
#include "HAL/PlatformTime.h"
#include "Misc/AutomationTest.h"
#include "Tests/AutomationEditorCommon.h"

namespace
{
const FVector Outside(350, 0, 0);
const FName ProbeTag(TEXT("AgentWorkflowProbe"));

class FExerciseDoor : public IAutomationLatentCommand
{
public:
    explicit FExerciseDoor(FAutomationTestBase* InTest) : Test(InTest), Started(FPlatformTime::Seconds()) {}

    bool Update() override
    {
        UWorld* World = GEditor ? GEditor->PlayWorld : nullptr;
        if (FPlatformTime::Seconds() - Started > 30.0)
        {
            Test->AddError(FString::Printf(TEXT("Door test timed out at phase %d"), Phase));
            return true;
        }
        if (!World || !World->HasBegunPlay())
        {
            return false;
        }

        if (Phase == 0)
        {
            Door = World->SpawnActor<AAgentWorkflowDoor>(FVector::ZeroVector, FRotator::ZeroRotator);
            Probe = World->SpawnActor<ATriggerBox>(Outside, FRotator::ZeroRotator);
            if (!Test->TestNotNull(TEXT("PIE door"), Door.Get()) ||
                !Test->TestNotNull(TEXT("PIE probe"), Probe.Get()))
            {
                return true;
            }
            Probe->Tags.Add(ProbeTag);
            auto* Shape = CastChecked<UShapeComponent>(Probe->GetRootComponent());
            Shape->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
            Shape->SetCollisionObjectType(ECC_WorldDynamic);
            Shape->SetCollisionResponseToAllChannels(ECR_Overlap);
            Shape->SetGenerateOverlapEvents(true);
            const float Yaw = Door->GetYaw();
            Test->TestTrue(TEXT("Door initially closed"), FMath::IsNearlyZero(Yaw, 1.f));
            Emit(TEXT("initial_closed"), Yaw);
            Probe->SetActorLocation(FVector::ZeroVector);
            Phase = 1;
        }
        else if (!Door.IsValid() || !Probe.IsValid())
        {
            Test->AddError(TEXT("PIE fixture disappeared during the test"));
            return true;
        }
        else if (Phase == 1 && FMath::IsNearlyEqual(Door->GetYaw(), 90.f, 1.f))
        {
            const float Yaw = Door->GetYaw();
            Emit(TEXT("opened"), Yaw);
            Probe->SetActorLocation(Outside);
            Phase = 2;
        }
        else if (Phase == 2 && FMath::IsNearlyZero(Door->GetYaw(), 1.f))
        {
            Emit(TEXT("closed"), Door->GetYaw());
            return true;
        }
        return false;
    }

private:
    static void Emit(const TCHAR* PhaseName, float Yaw)
    {
        UE_LOG(LogTemp, Display, TEXT("AGENT_UE_EVENT {\"scenario\":\"door_overlap\",\"phase\":\"%s\",\"yaw\":%.3f}"),
            PhaseName, Yaw);
    }

    FAutomationTestBase* Test;
    TWeakObjectPtr<AAgentWorkflowDoor> Door;
    TWeakObjectPtr<ATriggerBox> Probe;
    const double Started;
    int32 Phase = 0;
};
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAgentDoorOverlap, "Project.AgentWorkflow.DoorOverlap",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::ProductFilter)

bool FAgentDoorOverlap::RunTest(const FString&)
{
    UWorld* World = FAutomationEditorCommonUtils::CreateNewMap();
    if (!TestNotNull(TEXT("Transient test map"), World))
    {
        return false;
    }
    ADD_LATENT_AUTOMATION_COMMAND(FStartPIECommand(false));
    ADD_LATENT_AUTOMATION_COMMAND(FExerciseDoor(this));
    ADD_LATENT_AUTOMATION_COMMAND(FEndPlayMapCommand());
    return true;
}
#endif
