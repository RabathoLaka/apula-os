# Apula iOS

**Runtime development:** See the [Apula iOS runtime track](runtime/README.md) for the four upstream projects and the Gym Cosmos App Store acceptance test. The existing device console is not an emulator.

A browser control surface for **current iOS apps**. Apula opens an Appium XCUITest session, displays screenshots from the running iOS app and sends taps, long presses, swipes and text back to it. It is not an iOS kernel emulator or an App Store replacement. Session configuration is fixed by the host, not by the browser.

| Mode | Run | Requirements |
| --- | --- | --- |
| Simulator | A current, compatible iOS Simulator .app you may test, or one already installed in that simulator | Mac with full Xcode, a matching simulator runtime and Appium XCUITest |
| Real iPhone | A compatible app already legitimately installed on a paired iPhone, including an App Store app | Mac, iPhone, appropriate development setup and signed WebDriverAgent |
| Browser without a backend | No iOS execution | The browser is the device console; it does not run iOS or convert an IPA |

## Start an iOS Simulator session

Install Xcode and the iOS simulator runtime you need. Boot the device in Xcode, or find its UDID via `xcrun simctl list devices booted`. Install recent compatible [Appium](https://appium.io/docs/en/latest/quickstart/install/) and [XCUITest Driver](https://appium.github.io/appium-xcuitest-driver/latest/installation/).

```sh
appium driver install xcuitest
appium --address 127.0.0.1 --port 4723
```

In another terminal, using Node.js 22 or newer:

```sh
APULA_MODE=simulator APULA_UDID=<simulator-udid> APULA_APP=/absolute/path/Demo.app npm start
```

Use `APULA_BUNDLE_ID` instead of `APULA_APP` to control an already installed simulator app. Visit **http://127.0.0.1:4178**; choose **Start session**.

## Run an App Store app such as GymCosmos

GymCosmos is an iPhone App Store build, not a simulator fixture. On a real compatible iPhone, install it from the App Store normally, pair the device, and complete [XCUITest real-device configuration](https://appium.github.io/appium-xcuitest-driver/latest/preparation/real-device-config/) for WebDriverAgent on your Apple development team. Verify the app’s actual bundle ID from authorized device inventory; the numeric store ID is not the bundle ID.

```sh
APULA_MODE=device APULA_UDID=<paired-iphone-udid> APULA_BUNDLE_ID=<installed-app-bundle-id> npm start
```

If Appium requires explicit signing, set `APULA_TEAM_ID` and optionally `APULA_WDA_BUNDLE_ID` on the Mac. Neither is exposed in the UI. Apula does not provision devices, bypass signing, redistribute App Store binaries, or handle Apple credentials. Support depends on the Xcode/iOS/Appium versions picked by the host; GymCosmos has not been run in a verified Apula session.

## Remote use and limits

Keep both servers on loopback. From a trusted client, use SSH local forwarding to the Mac, then open the local URL. Do not publish either service to the web: the loopback console is single-user and has no account system. It enforces same-origin input, limits screenshots and command size, rejects external Host headers, and stores no recordings or typed input. Use the UI to save a frame when needed; avoid sharing sensitive captures.

The auto-refresh view uses screenshots, not video or audio streaming. Taps and swipes use normalized coordinates mapped to the active viewport. Type after focusing a field. The attached host and Appium logs are the place to diagnose signing, iOS permissions or device pairing.

## Verification

`npm run check && npm test` runs dependency-free checks, including input mapping, session lifecycle, real screenshot transport format, backend expiry, hostile origins and text target handling. The automated tests use a simulated Appium server. End-to-end acceptance requires starting a current simulator and a provisioned physical device, exercising a tap and a swipe, and confirming a new screenshot from each. No on-device acceptance claim is made until that has run.
