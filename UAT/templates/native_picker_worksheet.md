# Native Workstation Picker Qualification Worksheet (`save.native-workstation-picker`)

Use this worksheet for the `installed` execution profile on a supported desktop workstation browser (Chromium or Safari on macOS). Never infer this cell from automated OPFS, writable-handle shims, or headless browser downloads.

## Environment & Build Identity

- **Attempt ID**:
- **Operator / Reviewer Code**:
- **UTC Date & Time**:
- **Workstation OS & Version**:
- **Browser Name & Exact Build**:
- **Studio URL**:
- **Observed `/api/health` `candidate_digest`**:
- **Observed `/api/health` `static_ui_index_sha256`**:
- **Viewport Size**:

## Disposable Physical File SHA-256 Ledger

Compute `shasum -a 256` on disk at each step:

| File Role | Physical Path (disposable folder) | Byte Size | SHA-256 Before Action | SHA-256 After Action | Expected Relationship |
| --- | --- | --- | --- | --- | --- |
| Original baseline (`airplane_87_orig.mpd`) | | | | | Must stay 100% identical (`Before == After`) |
| `Save MPD As…` copy (`airplane_87_copy.mpd`) — initial write | | | *(absent)* | | Matches stamped 87-piece airplane |
| `airplane_87_copy.mpd` — after cancelling native picker on dirty edit | | | | | Unchanged on disk while Studio header retains `*` |
| `airplane_87_copy.mpd` — after ordinary `Save MPD` | | | | | Updated with brick edit; no second naming dialog if handle supported |

## Step-by-Step Observations

1. **Open disposable original** (`Open model…`):
   - Visible document badge:
   - Settled piece count (`Loaded 87 of 87`):
2. **`Save MPD As…` through native OS dialog** (`airplane_87_copy.mpd`):
   - Dialog mechanism observed (native File System Access picker vs OS Save-Download sheet):
   - Document badge updated to `airplane_87_copy.mpd`:
3. **Edit one brick & cancel `Save MPD As…` picker**:
   - Dirty asterisk (`*`) preserved after pressing Cancel in native dialog:
   - Any unexpected error banner:
4. **Commit `Save MPD` and reopen in a completely fresh browser profile**:
   - Distinguishing edited brick `(part_id, color_id, pose)` verified in fresh session:
   - Original `airplane_87_orig.mpd` untouched on disk:

## Close Attempt

Attach this completed worksheet and the reopened screenshot/MPD via `UAT/scripts/record.py finish`:

```sh
.venv/bin/python UAT/scripts/record.py finish "$attempt" PASS --reviewer <ID> \
  --note "Native OS picker verified on disposable physical files; original untouched, edited copy reopened." \
  --role worksheet="$attempt/worksheet.md" --role visual_or_saved_model=/path/to/airplane_87_copy.mpd
```
