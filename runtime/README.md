# Apula iOS runtime track

The acceptance target is an iPhone guest on **iOS 17 or later**, operated from a private browser, which downloads Gym Cosmos from the real App Store and opens that app inside the same guest. Neither the Apula OS device console nor an iOS kernel boot meets this target.

Apple's South African listing is [Gym Cosmos](https://apps.apple.com/za/app/gym-cosmos/id6760338618). Apple's public catalogue identifies it as com.gymcosmos.ios, store ID 6760338618, minimum iOS 17.0.

| Upstream | Contribution to evaluate | What remains missing |
| --- | --- | --- |
| [jprx-darwin-vm](https://github.com/Passw/jprx-darwin-vm) | Test repeatable modern Darwin boot with QEMU and track CPU/device-model compatibility. | Its supported system is a shell; no iPhone graphics, graphical apps or App Store. |
| [vphone-cli](https://github.com/Lakr233/vphone-cli) | Best candidate to test the modern iOS app and graphical guest lifecycle. Its documented guest RPC can provide device and app-state evidence. Observed source revision: b68544a7ea6c679e9cdc1e70010fc24efa9989ce. | Needs Apple-silicon macOS and Apple firmware. Upstream [issue #282](https://github.com/Lakr233/vphone-cli/issues/282) reports an App Store failure; a current clean guest has not passed our test. |
| [touchHLE](https://github.com/touchHLE/touchHLE) | Reference implementation for explicit app/framework compatibility and small regression fixtures. | Not a full modern iOS runtime. Do not infer ARM64, modern UIKit or App Store support from a legacy app running. |
| [QEMU-iOS](https://github.com/samhenrigold/qemu-ios) | Reference for separately testing screen, input and persistent storage with real guest code on legacy devices. | Its supported legacy devices cannot run the Gym Cosmos App Store build. |

These are separate implementations, not interchangeable modules. No upstream source, Apple firmware, app binary, account data or signing material is bundled here.

## vphone guest probe

On an already-running vphone guest, with its documented Launchpad CLI installed:

```sh
python3 runtime/acceptance.py --vm <guest-name>
```

This reads the live guest's OS version, App Store registration, production Gym Cosmos bundle registration, and verified foreground app via documented read-only RPC calls. It sends no credentials, changes no settings, and does not install anything.

For end-to-end acceptance, start with a clean guest and record a probe showing Gym Cosmos absent. In the **same** session, observe the normal App Store download and launch in the browser. Run the probe again with Gym Cosmos foregrounded. The probe independently verifies installed/foreground state, **not** where it was downloaded or whether the screen was viewed from a browser. Record those observations separately. Keep account details out of shared evidence.

```sh
python3 -m unittest runtime.test_acceptance -v
```

The automated suite uses controlled RPC responses; it is not an iOS VM run. No emulator or Gym Cosmos launch is being claimed by this commit.

## Linux host resource screen

The [vphone-linux upstream](https://github.com/YahiaAngelo/vphone-linux) reports a graphical iOS guest and publishes its host requirements. This is a candidate for graphics compatibility, not an established route to App Store downloads.

Run `python3 -m runtime.host_preflight --workspace .` before reserving a Linux test host. It checks reported memory, free disk space and accessible graphics device nodes without installing software or making system changes. A sufficient host still needs separate Vulkan and legitimate App Store validation. This screen does not boot a virtual machine.

The 16 December cloud check reported 9.7 GiB of RAM, 17.8 GiB free and no accessible graphics device node. It did not meet the upstream's documented configuration. No boot or install was attempted.
