GUIDANCE: negation, modality and defaults

Every negation (no, not, never, unless, without, except), every modal (must, should, may, can,
always, never) and every default stays as the source has it: the same words or words of the same
force, none added, dropped or swapped. A replacement that softens must to should, or drops a not,
changes the documented behaviour and is recorded against the file as a meaning defect.

  source:   The handle must not be used after Release returns; by default the pool frees it.
  defect:   The handle should not be used once Release returns, and the pool may free it.
  accepted: Once Release returns, using the handle is forbidden; the pool frees it by default.
