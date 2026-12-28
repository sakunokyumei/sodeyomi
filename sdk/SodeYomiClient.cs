// Unity coroutine. The host passes a moderated UTF-8 snapshot and owns playback.
using System;
using System.Collections;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;

public static class SodeYomiClient
{
    [Serializable] public class Decision {
        public string action, reason, emotion, motion;
        public int index = -1; // Only read for reply/react/play.
    }
    public static IEnumerator Decide(string json, Action<Decision> complete) {
        using (var req = new UnityWebRequest("http://127.0.0.1:8766/v1/decide", "POST")) {
            req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json));
            req.downloadHandler = new DownloadHandlerBuffer();
            req.SetRequestHeader("Content-Type", "application/json");
            req.timeout = 2;
            req.redirectLimit = 0;
            yield return req.SendWebRequest();
            Decision d = null;
            if (req.result == UnityWebRequest.Result.Success) {
                try { d = JsonUtility.FromJson<Decision>(req.downloadHandler.text); }
                catch (ArgumentException) { }
            }
            complete(d != null && !String.IsNullOrEmpty(d.action) ? d :
                new Decision { action = "wait", reason = "unavailable" });
        }
    }
}
