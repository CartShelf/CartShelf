# Code signing policy

**DRAFT. CartShelf 0.9 is a beta and is NOT signed.** Nothing has been applied for or accepted.

## Today: the unsigned beta

- Windows shows no maker for it, and Windows or a virus scanner may warn about it or block it.
- Every release has its checksums: a list, `SHA256SUMS.txt`, with the checksum of each Windows and handheld file, or, in a
  handheld-only release, `cartshelf.zip.sha256` beside the zip.
- A checksum shows that your download is the file in the release. It does not say who made it, and it is not a signature.

### Check a download

Windows (PowerShell), then compare with the list:

    Get-FileHash .\NAME-OF-THE-FILE -Algorithm SHA256

Linux: `sha256sum -c --ignore-missing SHA256SUMS.txt` (handheld-only release: `sha256sum -c cartshelf.zip.sha256`)

## Planned for Windows: SignPath Foundation

The line below may be shown only once SignPath has accepted the project:

> Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org)

- **What would be signed:** `CartShelf.exe`, `ScrapeHelper.exe` and the setup program (with its uninstaller), built from this repository by its GitHub Actions
  workflow. The programs are signed first, then the setup is made from them and signed, then the checksums are made.
- **Not signed as ours:** ready-made open-source parts by others (Python, pygame-ce, SDL), included unchanged: [CREDITS.md](../CREDITS.md). FFmpeg is not included ([FFMPEG.md](FFMPEG.md)).
- **The handheld zip** is Python and shell files for Knulli, so a Windows signature doesn't fit it. It stays with the SHA-256 list.
- Windows will name **SignPath Foundation** as the publisher. Product name (CartShelf) and version are the same in every file of a release.
- **Each release is approved by hand** before it is signed.
- **Roles:** Authors / committers [TO FILL: link] · Reviewers [TO FILL] (every change from outside the team is reviewed) · Approvers [TO FILL]
- Everyone uses two-step sign-in, at GitHub and at SignPath.

## Privacy and removing it

- [PRIVACY.md](PRIVACY.md) lists everything that is sent and how to stop it.
- Windows Settings > Apps > CartShelf > Uninstall; the zip version: delete its folder. The uninstaller asks before it removes settings in
  `%APPDATA%\CartShelf`; your games are not touched. Handheld: [HANDHELD.md](HANDHELD.md#remove-it).
