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
    // One instance per stream. Return -1 for actions outside the current packet.
    public sealed class Channel {
        private long generation;
        public void Cancel() { generation++; }
        public IEnumerator Decide(string json, Func<string,int> count,
                                  Func<Decision,bool> stillAllowed, Action<Decision> complete) {
            long ticket = ++generation;
            return Send(json, d => {
                if (ticket != generation) return;
                bool indexed = d.action == "reply" || d.action == "play" || d.action == "react";
                if ((!indexed || (d.index >= 0 && d.index < count(d.action))) &&
                    stillAllowed(d) && ticket == generation) complete(d);
                else complete(new Decision { action = "wait", reason = "unavailable" });
            });
        }
    }

    private static IEnumerator Send(string json, Action<Decision> complete) {
        using (var req = new UnityWebRequest("http://127.0.0.1:8766/v1/decide", "POST")) {
            req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json));
            req.downloadHandler = new DownloadHandlerBuffer();
            req.SetRequestHeader("Content-Type", "application/json");
            req.timeout = 2;
            req.redirectLimit = 0;
            yield return req.SendWebRequest();
            Decision d = null;
            if (req.result == UnityWebRequest.Result.Success) {
                try {
                    d = new Decision();
                    JsonUtility.FromJsonOverwrite(req.downloadHandler.text, d);
                }
                catch (ArgumentException) { d = null; }
            }
            complete(d != null && !String.IsNullOrEmpty(d.action) ? d :
                new Decision { action = "wait", reason = "unavailable" });
        }
    }
}
