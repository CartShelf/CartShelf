# Code signing policy

**CartShelf 0.9 is a beta and its downloads are not signed yet.** Signing through SignPath Foundation is being applied for (below).

## Today: the unsigned beta

- Windows shows no maker for it, and Windows or a virus scanner may warn about it or block it.
- Every release has its checksums: a Windows release has a list, `SHA256SUMS.txt`, with the checksum of each
  Windows file; a handheld release has `cartshelf.zip.sha256` beside the zip.
- A checksum shows that your download is the file in the release. It does not say who made it, and it is not a signature.

### Check a download

Windows (PowerShell), then compare with the list:

    Get-FileHash .\NAME-OF-THE-FILE -Algorithm SHA256

Linux: `sha256sum -c --ignore-missing SHA256SUMS.txt` (handheld release: `sha256sum -c cartshelf.zip.sha256`)

## Planned for Windows: SignPath Foundation

The line below may be shown only once SignPath has accepted the project:

> Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org)

- **What would be signed:** `CartShelf.exe`, `ScrapeHelper.exe` and the setup program (with its uninstaller), built from this repository by its GitHub Actions
  workflow ([build-windows.yml](../.github/workflows/build-windows.yml), on GitHub's own machines). The programs and the uninstaller are signed
  first, then the zips and the setup are made from them and the setup is signed, then the checksums are made. What SignPath may sign is listed
  in [.signpath/](../.signpath/artifact-configurations/): only those files, by name, and only with the product name CartShelf.
- **Not signed as ours:** ready-made open-source parts by others (Python, pygame-ce, SDL), included unchanged: [CREDITS.md](../CREDITS.md). FFmpeg is not included ([FFMPEG.md](FFMPEG.md)).
- **The handheld zip** is Python and shell files for Knulli, so a Windows signature doesn't fit it. It stays with the SHA-256 list.
- Windows will name **SignPath Foundation** as the publisher. Product name (CartShelf) and version are the same in every file of a release.
- **Each release is approved by hand** before it is signed.
- **Roles:**
  - Committers and reviewers: the project's owner, [MagicHorse-ui](https://github.com/MagicHorse-ui). CartShelf is programmed by Claude
    (Anthropic's AI) under the owner's direction; every change is committed by the owner's account.
  - Changes from anyone else come as pull requests and are reviewed by the owner before they are merged.
  - Approvers: [MagicHorse-ui](https://github.com/MagicHorse-ui). Nothing is signed without an approver's OK at SignPath.
- Everyone uses two-step sign-in, at GitHub and at SignPath.

## Privacy and removing it

- [PRIVACY.md](PRIVACY.md) lists everything that is sent and how to stop it.
- Windows Settings > Apps > CartShelf > Uninstall; the zip version: delete its folder. The uninstaller asks before it removes settings in
  `%APPDATA%\CartShelf`; your games are not touched. Handheld: [HANDHELD.md](HANDHELD.md#remove-it).
