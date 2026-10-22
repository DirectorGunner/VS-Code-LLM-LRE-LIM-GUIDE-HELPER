GUIDANCE: shared word runs

A replacement is refused when it shares a run of consecutive words with the source as long as the
AUTHOR CONTRACT's verbatim_run_words, counted over the spans you write in one sentence or cell,
and the protected tokens inside the run count as words.
Changing the first verb and keeping the rest is the usual cause. Rebuild the sentence instead: a
new subject, a different clause order, other connectives, the same tokens in the same order. Keep
every shared run well under that limit.

  source:   Call RegisterComponent on the actor before BeginPlay runs so that the component ticks on
            the first frame of the level.
  refused:  Invoke RegisterComponent on the actor before BeginPlay runs so that the component ticks on
            the first frame of the level.
  accepted: The component ticks on the level's first frame only once RegisterComponent has run on the
            actor ahead of BeginPlay.
