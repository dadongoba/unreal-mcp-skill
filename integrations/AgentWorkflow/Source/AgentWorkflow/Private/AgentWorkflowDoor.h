#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "AgentWorkflowDoor.generated.h"

class UBoxComponent;
class USceneComponent;

// Test fixture. Project doors should be exercised by separate project tests.
UCLASS(NotBlueprintable, Transient)
class AAgentWorkflowDoor : public AActor
{
    GENERATED_BODY()

public:
    AAgentWorkflowDoor();
    virtual void Tick(float DeltaSeconds) override;
    float GetYaw() const;

private:
    UPROPERTY()
    TObjectPtr<UBoxComponent> Trigger;

    UPROPERTY()
    TObjectPtr<USceneComponent> Pivot;

    bool bOpen = false;

    UFUNCTION()
    void ProbeEntered(UPrimitiveComponent* Component, AActor* Other, UPrimitiveComponent* OtherComponent,
        int32 BodyIndex, bool bFromSweep, const FHitResult& Sweep);

    UFUNCTION()
    void ProbeExited(UPrimitiveComponent* Component, AActor* Other, UPrimitiveComponent* OtherComponent,
        int32 BodyIndex);
};
