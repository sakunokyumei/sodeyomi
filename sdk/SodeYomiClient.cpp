// Unreal Engine 5. Add "HTTP" and "Json" to the module dependencies.
#include "CoreMinimal.h"
#include "HttpModule.h"
#include "Interfaces/IHttpRequest.h"
#include "Interfaces/IHttpResponse.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonSerializer.h"

void RequestSodeYomi(const FString& Snapshot, TFunction<void(FString, int32)> Complete)
{
    const auto Request = FHttpModule::Get().CreateRequest();
    Request->SetURL(TEXT("http://127.0.0.1:8766/v1/decide"));
    Request->SetVerb(TEXT("POST"));
    Request->SetHeader(TEXT("Content-Type"), TEXT("application/json"));
    Request->SetContentAsString(Snapshot);
    Request->SetTimeout(2.0f);
    auto Callback = MakeShared<TFunction<void(FString, int32)>>(MoveTemp(Complete));
    auto Finish = [Callback](FString Action, int32 Index) {
        if (*Callback) {
            auto Invoke = MoveTemp(*Callback);
            *Callback = nullptr;
            Invoke(Action, Index);
        }
    };
    Request->OnProcessRequestComplete().BindLambda(
        [Finish](FHttpRequestPtr, FHttpResponsePtr Response, bool Ready) {
            FString Action;
            int32 Index = INDEX_NONE;
            TSharedPtr<FJsonObject> Object;
            if (Ready && Response.IsValid() && Response->GetResponseCode() == 200 &&
                FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Response->GetContentAsString()), Object)
                && Object.IsValid() && Object->TryGetStringField(TEXT("action"), Action)) {
                Object->TryGetNumberField(TEXT("index"), Index);
                Finish(Action, Index);
            } else {
                Finish(TEXT("wait"), INDEX_NONE);
            }
        });
    if (!Request->ProcessRequest()) Finish(TEXT("wait"), INDEX_NONE);
}
