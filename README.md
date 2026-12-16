# 60rs Ticket Alert

**60rs Ticket Alert** is an Android app project designed to help users monitor movie-ticket availability and receive alerts when matching shows or seats become available.

## What it does

- Monitors configured cinema locations and show dates.
- Checks for newly available or changed show information.
- Sends app notifications when alert conditions are detected.
- Uses a cloud backend and database to keep the app connected across devices and networks.

## Android app installation

1. Open the [latest releases page](https://github.com/nirmal1432/60rs-ticket-alert/releases/latest).
2. Download the Android APK attached to the latest release.
3. Open the downloaded APK on your Android phone.
4. If Android asks, allow installation from that source, then tap **Install**.
5. Open **60rs Ticket Alert** and follow the in-app steps.

**APK availability:** An installable APK must be attached to a GitHub Release before users can download and install the app from the releases page. If no APK asset is shown there yet, a release build still needs to be created and uploaded.

## Create an installable APK release

A maintainer can create a downloadable APK from GitHub:

1. Open the repository's **Actions** tab.
2. Select **Build and Publish Android APK**.
3. Click **Run workflow**, keep the default tag `v1.0.0` (or enter a new tag such as `v1.0.1`), then run it.
4. Wait for the workflow to finish successfully.
5. Open **Releases** and download `app-release.apk`.

The workflow builds the Android app with the hosted API URL configured, then attaches the APK to a GitHub Release. Do not reuse a release tag that already exists.

## Build from source

This project uses Flutter.

1. Install Flutter and the Android SDK.
2. Clone this repository:
   ```bash
   git clone https://github.com/nirmal1432/60rs-ticket-alert.git
   cd 60rs-ticket-alert/mobile_app
   ```
3. Install dependencies:
   ```bash
   flutter pub get
   ```
4. Build the Android APK:
   ```bash
   flutter build apk --release
   ```
5. The APK is generated at:
   ```
   build/app/outputs/flutter-apk/app-release.apk
   ```

## Project structure

- `backend/` — API and application backend.
- `scanner/` — ticket availability scanning.
- `mobile_app/` — Flutter Android application.
- `.github/workflows/` — GitHub Actions workflows.

## Notes

- This repository contains the project source code.
- A GitHub Release with an APK is required for a simple tap-to-download installation.
- Availability checks depend on the upstream ticketing service and may be affected by that service's availability or access restrictions.

## Support

For bugs or suggestions, please open an issue in this repository.
