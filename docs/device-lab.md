# Apula Device Lab

Private device-session manager for Apula, targeting GymCosmos by default. This is separate from the existing IPA runtime. It needs a real App Store-capable backend; it does not simulate an App Store or claim that a backend capability advertisement proves a successful installation.

Run `python3 -m runtime.device_lab` from the Apula checkout. The interface is available on the same machine at `http://127.0.0.1:8765`. By design, do not expose this loopback-only tool through a public reverse proxy.

To connect a trusted local adapter, configure `APULA_DEVICE_BACKEND_PORT` and `APULA_VIEWER_ORIGIN`. It must provide:

- `GET /capabilities`: JSON object containing `platform: "ios"`, integer `ios_major`, and `app_store: true` when actually supported.
- `POST /sessions`: take the stated platform, minimum iOS, official App Store URL and maximum session lifetime. Return the lease id and a private HTTPS viewer URL on the configured origin. The adapter enforces the maximum lifetime independently of the lab process.
- `DELETE /sessions/{id}`: release the device. The lab keeps a lease reserved until release succeeds or the process ends; the adapter still enforces expiry.

The lab does not handle Apple credentials or purchases. The session does not count as accepted until the real Gym Cosmos app is installed from the store, launches, and saves a workout.
