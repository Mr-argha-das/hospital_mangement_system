# Face Attendance — WeCare HMS

> Phase 3: nurse ka face + GPS attendance. Ye document privacy/security ke liye zaruri hai.

## Kya store hota hai (aur kya NAHI)

| Data | Store? | Kahan |
|---|---|---|
| Face **embeddings** (6 poses × vector) | ✅ | `nurse_face_templates.embeddings` |
| Enrollment ki **raw photos** | ❌ **Kabhi nahi** | decode ke turant baad sirf embedding banti hai, bytes fek diye jate hain |
| Embeddings API responses mein | ❌ **Kabhi nahi** | sirf `poses` count dikhta hai |
| Base64 images logs mein | ❌ **Kabhi nahi** | sirf nurse id / action / reason / score |
| `face_punch_logs` (har attempt, failures samet) | ✅ | audit + fraud review — ismein sirf metadata hai |
| `nurse_attendances` (ek row per nurse per day) | ✅ | punch in/out time, GPS, method, face_score |
| Attendance GPS | ✅ | punch ke waqt ka lat/lng/accuracy (latest punch overwrite) |

**EXIF strip:** har image Pillow se verify + dobara encode hoti hai — camera GPS/serial
jaisa metadata nikal jata hai (privacy rule).

## Engines (`FACE_ENGINE` env)

| Value | Kya hai | Kab use karein |
|---|---|---|
| `mock` | sha256-derived deterministic embedding, zero ML; no face detection or cross-pose identity check | tests only |
| `opencv` (repository default) | offline Haar cascade + EXIF-normalized crop → L2-normalised pixel vector; overlapping and tiny secondary detections are filtered; cross-pose identity consistency is not checked because pixel vectors are pose-sensitive | local/dev best effort only; Haar + pixel vectors are not production-grade biometrics |
| `api` | external service (`FACE_API_URL`, `FACE_API_KEY`) | production integration only after the provider's face detection, matching, and liveness are reviewed |

`FaceMatcher` ek Protocol hai — engine badalne par sirf factory change hoti hai,
punch rules untouched.

## Re-enrollment kaise karein

1. Nurse `DELETE /nurse/face/enroll` — purana template delete.
2. Phir `POST /nurse/face/enroll` mein **bilkul 6 images** (alag poses).
3. Har image mein **ek hi chehra**; sab 6 ek hi insaan ke hone chahiye
   (pairwise similarity ≥ threshold, warna 422).
4. (Phase 5) Admin `GET /admin/nurse/{id}/face/reset` se bhi reset kar sakega.

## Threshold tuning (`FACE_MATCH_THRESHOLD`, default `0.85`)

- Ye **cosine similarity** cutoff hai: stored 6 embeddings mein se best score
  isse upar hona chahiye (warna punch reject + log).
- Abhi default rakha gaya hai — **real data se tune karna hai**:
  1. Apne nurses ke 6-pose enrollment + roz ke punch samples jama karo.
  2. Genuine pairs (wahi insaan) aur imposter pairs (doosra insaan) ke scores nikalo.
  3. Threshold aise chuno ki **FAR** (galat accept) aur **FRR** (galat reject)
     dono acceptable hon — security zyada zaruri hai to threshold **badhao**
     (mushkil match, kam false-accept).
  4. Har badalne ke baad `docs` mein date + rationale note karo.
- Enroll-time **consistency check** bhi isi threshold use karta hai.

## GPS rules (har punch par)

1. GPS mandatory — missing → 422 (`Location share karein...`)
2. `accuracy` > **1000 m** → 422 (`Precise location on karein`)
3. Duty ke coordinates ho to haversine distance ≤ `ATTENDANCE_RADIUS_METERS`
   (default **300 m**) → warna 422
4. Background pings (`POST /nurse/location/update`): sirf checked-in nurse ki,
   accuracy > 1000 m ignore, **1 write / 20 sec** throttle, check-out ke baad band.

## Rate limiting

Max **5 failed attempts / 10 minute / nurse** → 429. Har attempt `face_punch_logs`
par logged (success aur failure dono).

## Retention (abhi)

- Face template: jab tak nurse khud delete/re-enroll na kare ya Phase 5 mein
  admin reset na kare — **indefinite** (policy Phase 5 mein final hogi).
- `face_punch_logs` / `nurse_attendances`: audit ke liye indefinite; retention
  policy Phase 5 ke admin settings mein decide hogi.
