# YouTube Transcript API Reference

Base URL: `https://api.agentbody.io`. Call `GET /v1/youtube/transcript` with `Authorization: Bearer <API_KEY>`.

| Query field | Type | Required | Rules |
|---|---|---:|---|
| `url` | string (URI) | Yes | Non-empty YouTube video URL |
| `language` | string | No | Requested subtitle language |

The response contains text and ordered timed segments. Report unavailable existing captions or languages rather than fabricating a transcript.
