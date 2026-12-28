# Studio limitations

These are current limits, not planned buttons.

- Generation needs `GEMINI_API_KEY` or `FAL_KEY`, paid generation switched on, caps, and the user's approval. Without that, a from-scratch request can only make labelled simulated shots, and only when simulated generation is on.
- Direct publishing is not connected. Publish prepares the post details for copying.
- Card checkout is not connected, and users can still set their own plan through `PUT /api/v1/subscriptions/me`.
- The Edit view approximates colour and motion. Transitions, looks and built-in sounds appear in the Rendered view.
- The live API does not have working S3 storage. The Studio refuses to start in the cloud until that storage is available. Cloud rendering is off by default.
- There is no text behind a subject, no segmentation, masking or tracking, and no keyframe or speed-ramp editor.
- There is no subtitle translation, and no command that makes three versions at once.
- HEIC photos are not accepted.
- Beat matching to an uploaded track needs librosa, which is not installed in the slim API image. The built-in music beds have a fixed pulse.
- The built-in music and sound effects are simple synthesised sounds. Music search offers public-domain tracks from Openverse, or upload a track you have the rights to.
- Camera looks are colour simulations. They are not footage from those cameras.
- The quality report measures the file and applies a few platform guidelines. It does not judge acting, taste or originality, and it does not predict views.
- The older Swappy score is not a validated virality model. See the quality skill and the state document.
- A language-model plan can fail its schema. The Studio then uses a simpler built-in plan and says so.
- "Three versions", public-figure likeness and copied reference footage are refused or left undone on purpose.
