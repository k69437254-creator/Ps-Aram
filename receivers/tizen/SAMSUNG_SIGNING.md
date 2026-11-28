# Samsung TV signing and installation prerequisites

## Why the normal CI WGT is not installable

The normal `tizen-receiver-ci.yml` workflow builds with the Tizen SDK's built-in
(default) developer certificates. Its artifact is a development/structure-check
artifact only. It is **not** evidence of Samsung-authorized signing and must not
be described as installable on a current Samsung TV or TV Emulator.

Samsung's installation policy for Samsung TV Extension 7.0.1 and later requires
Samsung-certificate-signed applications even on the TV Emulator. A local
self-signed Tizen author certificate or the SDK's default developer certificate
is not a substitute for a Samsung Certificate Profile.

## What a valid Samsung TV signing profile needs

A Samsung TV Certificate Profile contains a Samsung-issued author certificate
and a Samsung-issued distributor certificate. The distributor certificate must
include the DUID of every target TV (or TV Emulator) on which the app is to be
installed. A profile made for one DUID does not automatically authorize an
unregistered physical TV.

The official Samsung certificate workflow requires:

1. A Samsung Developer account and browser sign-in for Samsung online-CA author
   certificate issuance.
2. The actual target Samsung TV DUID, or a DUID obtained from a Samsung TV
   Emulator. Samsung's TV menu exposes the physical TV DUID at **Menu → Support
   → Contact Samsung → Unique Device ID**.
3. A distributor certificate generated with that DUID and the intended
   privilege (`Public` for ordinary public applications, unless Samsung's
   program requires otherwise).
4. A Certificate Profile created from those Samsung-issued certificates.

A general-purpose Tizen emulator is not the Samsung TV Emulator. Do not use a
DUID from a non-TV Tizen emulator for a Samsung TV distributor certificate.

## Creating the certificates on a supported desktop

The Tizen SDK/TV Emulator must be installed on a supported desktop host. An
Android Termux/ARM64 shell is not a substitute for the x86-64 desktop SDK and
TV Emulator environment used by this workflow. Do not attempt to manufacture a
DUID or certificate in CI.

Use the Samsung-maintained `tizen-agent-skills` project at the same pinned
revision used by PS-Link (`e0df053c4058de822c3c9d9c0dd957012b37852b`). On the
supported desktop, install Node.js 22+ and the Tizen SDK prerequisites, then
fetch and build Samsung's CLI from that exact revision:

```bash
git clone https://github.com/Samsung/tizen-agent-skills.git "$HOME/tizen-agent-skills"
git -C "$HOME/tizen-agent-skills" checkout e0df053c4058de822c3c9d9c0dd957012b37852b
cd "$HOME/tizen-agent-skills/tizen-sdk-skills/tizen-cli"
npm install --global pnpm@9.15.5
pnpm install --frozen-lockfile
pnpm run build
```

Install the Tizen 10.0 SDK and Samsung TV extension using the pinned Samsung
installer scripts, then configure the CLI against that SDK:

```bash
cd "$HOME/tizen-agent-skills/tizen-sdk-skills/common"
bash scripts/tizen-sdk-install/tizen-sdk-install.sh --path "$HOME/tizen-sdk" --platform 10.0 --download-jobs 4
bash scripts/tizen-tv-sdk-install/tizen-tv-sdk-install.sh --sdk-path "$HOME/tizen-sdk" --download-jobs 4
cd "$HOME/tizen-agent-skills/tizen-sdk-skills/tizen-cli"
node bin/tizen-sdk.js sdk-init --sdk-path "$HOME/tizen-sdk"
```

Run the following emulator and certificate commands from
`$HOME/tizen-agent-skills/tizen-sdk-skills/tizen-cli` so `bin/tizen-sdk.js`
resolves correctly. If no physical Samsung TV is available, create and launch the **TV** Emulator
(not the standard Tizen emulator) on a supported desktop with hardware
virtualization:

```bash
node bin/tizen-sdk.js create-emulator --action create --profile tv \
  --vm-name PSLinkSamsungTV --size 1080 --launch
node bin/tizen-sdk.js device-manager --action list
```

Use the connected TV Emulator serial reported by the device list to obtain its
DUID:

```bash
node bin/tizen-sdk.js certificate-manager --action acquire-duid --serial "TV_EMULATOR_SERIAL"
```

Save the returned DUID to a local file, one DUID per line. Then request the
Samsung author and distributor certificates. The password prompt is hidden;
complete the Samsung Account browser sign-in when it opens. Do not put
certificate passwords in chat, shell history, or source files. The CLI prompts
for them without echoing the input.

```bash
node bin/tizen-sdk.js certificate-manager \
  --action generate-samsung-author \
  --profile-name PSLinkSamsungTV \
  --identity "PS Link Developer" \
  --prompt-password

node bin/tizen-sdk.js certificate-manager \
  --action generate-samsung-distributor \
  --profile-name PSLinkSamsungTV \
  --duid-file "$HOME/pslink-tv-duids.txt" \
  --privilege Public \
  --prompt-password

node bin/tizen-sdk.js certificate-manager \
  --action create-samsung-profile \
  --profile-name PSLinkSamsungTV --privilege Public --active
```

The CLI's `get-sdk-data-path` command reports the actual Tizen SDK data path.
The resulting certificate files are stored under:

```text
<TIZEN_SDK_DATA_PATH>/keystore/samsung/PSLinkSamsungTV/author.p12
<TIZEN_SDK_DATA_PATH>/keystore/samsung/PSLinkSamsungTV/distributor.p12
```

Back up the author certificate and its password securely. Keep the same author
certificate for future app updates. Never commit either certificate, password,
DUID, exported profile, or a keystore backup to Git.

## Supplying the certificates to GitHub Actions

In the repository's **Settings → Secrets and variables → Actions**, create these
four repository secrets:

- `TIZEN_SAMSUNG_AUTHOR_P12_B64`: base64 of `author.p12` (one line).
- `TIZEN_SAMSUNG_DISTRIBUTOR_P12_B64`: base64 of `distributor.p12` (one line).
- `TIZEN_SAMSUNG_AUTHOR_PASSWORD`: password used for `author.p12`.
- `TIZEN_SAMSUNG_DISTRIBUTOR_PASSWORD`: password used for `distributor.p12`.

On Linux, produce each base64 value locally (do not paste it into chat):

```bash
base64 -w0 "/path/to/author.p12"
base64 -w0 "/path/to/distributor.p12"
```

Only paste these values into the corresponding GitHub secret fields. The signed
workflow reconstructs temporary certificate files on the ephemeral GitHub
runner, validates that the PKCS#12 files open with the supplied passwords and
that the distributor certificate contains a deviceid subjectAltName, creates a
Samsung signing profile with Samsung's maintained certificate-manager, and
builds using the explicit profile. Temporary password files are removed after
packaging; the workflow does not print certificate passwords.

After the four secrets exist, run **Actions → PS-Link Samsung TV signed WGT →
Run workflow**. The artifact is a Samsung-profile-signed candidate. Physical TV
installation, launch, pairing, HLS playback, audio, captions, and stability must
still be tested on the registered target device before calling the platform
production-ready.

## Important limitations

- The scripts cannot obtain Samsung CA approval without a Samsung Account and
  the interactive online-CA sign-in.
- They cannot invent a real TV DUID. It must come from the target Samsung TV or
  Samsung TV Emulator.
- The signed workflow cannot run successfully until the four repository
  secrets are supplied from real Samsung-issued `.p12` files.
- A successful WGT build or certificate-file check does not replace a physical
  install/device test or Samsung store certification.
