# Studio limitations

These are current limits, not planned buttons.

- Real image and video generation has not been run. It needs `FAL_KEY` or `GEMINI_API_KEY`, paid generation switched on, caps, and your approval. Without that, a from-scratch request can only make labelled simulated shots, and only when simulated generation is on.
- The live API does not have working S3 storage. The Studio refuses to start in the cloud until that storage is available. Cloud rendering is off by default.
- There is no text behind a subject, no segmentation, masking or tracking, and no keyframe or speed-ramp editor.
- There is no subtitle translation, and no command that makes three versions at once.
- HEIC photos are not accepted.
- Beat matching to an uploaded track needs librosa, which is not installed in the slim API image. The built-in music beds have a fixed pulse.
- The built-in music and sound effects are simple synthesised sounds. For a finished ad, upload a track you have the rights to.
- Camera looks are colour simulations. They are not footage from those cameras.
- The quality report measures the file and applies a few platform guidelines. It does not judge acting, taste or originality, and it does not predict views.
- The older Swappy score is not a validated virality model. See the quality skill and the state document.
- A language-model plan can fail its schema. The Studio then uses a simpler built-in plan and says so.
- "Three versions", public-figure likeness and copied reference footage are refused or left undone on purpose.
