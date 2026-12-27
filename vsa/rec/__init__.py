"""Recording module and live analysis (since 0.10.0): selection of the ADC, level meters, waveform/spectrogram/FFT in real time, live evaluation of a track,
recording to WAV/FLAC and a simple editing of the recording.

The package is divided so that everything except the window can be tested without a sound card (a simulated ADC `FakeBackend`):
  backend  - list of ADCs, supported sampling rates and bit depths, the input stream (sounddevice / simulated)
  config   - remembered settings (recorder.json)
  spool    - writing the recording to disk, reading, list of sections (editing)
  dsp      - meters, waveform envelope, spectrogram, FFT, noise estimate
  engine   - Recorder: stream → gain → meters/memory/writing
  live     - live analysis of the selected track and the position of the stylus on the record
  gui      - the Recording module window (Tk)
"""
