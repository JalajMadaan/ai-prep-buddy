# Barge-in manual test (M5-T3)

Barge-in = you interrupt the interviewer mid-sentence; it stops talking and
listens, and its history keeps only the words it actually spoke. There is no
automated end-to-end test for this (it needs a real mic + audio pipeline), so
this is the manual script the ticket's AC asks for.

## Run

```bash
# one-time: fetch the Silero/turn models
uv run --project backend --group voice python -m voice_agent download-files

# talk on your own mic/speakers
uv run --project backend --group voice python -m voice_agent console
```

## Steps

1. Wait for the interviewer's opening question to start playing.
2. **While it is still talking**, say a full phrase — at least ~2 words, e.g.
   *"hang on, can you repeat that?"*. (One-word backchannels like "uh" or "yeah"
   should **not** interrupt — that is the `min_words` / `min_duration` gate.)
3. Confirm the interviewer **stops speaking** almost immediately and listens.
4. Look in the console log for a line:

   ```
   voice_interruption  spoken_words=<n>  spoken_text="<the words it had said>"
   ```

   `spoken_text` is only the portion that played before you cut in — proof that
   history was trimmed to spoken audio, not the full generated line.

## Expected

- A short backchannel ("yeah", "mm-hm") does **not** stop the interviewer.
- A real phrase **does** stop it, and exactly one `voice_interruption` line is
  logged for that cut, with a word count ≤ the full question length.
- After interrupting, the conversation continues from your turn; the interviewer
  does not believe it finished the question it was cut off on.

## Tunables (`.env`, defaults in `app/config.py`)

| Var | Default | Effect |
|---|---|---|
| `VOICE_MIN_INTERRUPTION_WORDS` | `2` | words you must speak before it counts as a barge-in |
| `VOICE_MIN_INTERRUPTION_DURATION` | `0.5` | seconds of speech before it counts |
| `VOICE_ENDPOINTING_MIN_DELAY` | `1.5` | pause before your turn is considered done |
| `VOICE_ENDPOINTING_MAX_DELAY` | `8.0` | hard cap on that pause |

Raising `MIN_INTERRUPTION_WORDS` makes barge-in harder to trigger (fewer false
interruptions, slower to react). M5-T4 measures the false-interruption rate to
tune these.
