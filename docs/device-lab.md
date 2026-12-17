# Apula Device Lab

Private device-session manager for Apula, targeting GymCosmos by default. This is separate from the existing IPA runtime. It needs an iOS emulator that genuinely supports App Store installs; it does not simulate an App Store or claim that a backend capability advertisement proves a successful installation.

Run `python3 -m runtime.device_lab` from the Apula checkout. The interface is available on the same machine at `http://127.0.0.1:8765`. By design, do not expose this loopback-only tool through a public reverse proxy.

To connect a trusted local adapter, configure `APULA_DEVICE_BACKEND_PORT` and `APULA_VIEWER_ORIGIN`. It must provide:

- `GET /capabilities`: JSON object containing `platform: "ios"`, `runtime_kind: "emulator"`, integer `ios_major`, and `app_store: true` when actually supported.
- `POST /sessions`: take the stated platform, emulator runtime kind, minimum iOS, official App Store URL and maximum session lifetime. Return the lease id and a private HTTPS viewer URL on the configured origin. The adapter enforces the maximum lifetime independently of the lab process.
- `DELETE /sessions/{id}`: release the device. The lab keeps a lease reserved until release succeeds or the process ends; the adapter still enforces expiry.

The lab does not handle Apple credentials or purchases. The session does not count as accepted until the real Gym Cosmos app is installed from the store, launches, and saves a workout.

## Device inventory and session actions

The Lab uses App Store availability as a prerequisite, not a simulated feature.
Adapters may expose `devices` in their capability response: an array of objects
with `id`, `name`, `ios_major`, `app_store`, `runtime_kind: "emulator"` and optional `available`.
An adapter with no inventory selects a compatible iPhone automatically.
The selected device is passed as `device_id` when opening the lease.

Adapters may advertise `actions`: `open-store`, `home`, `rotate` or
`screenshot`. Return an optional subset at lease creation to restrict actions
for that device. The Lab forwards only supported actions to
`POST /sessions/{id}/actions/{action}`. The `open-store` request includes the
official Gym Cosmos listing; the adapter must open it inside the iPhone. For
`screenshot`, the response must include a private HTTPS `artifact` URL on
the same configured viewer origin. An action acknowledgement is not proof
that a download or installation completed. This module does not include a
live iPhone provider or use Pcloudy services.
