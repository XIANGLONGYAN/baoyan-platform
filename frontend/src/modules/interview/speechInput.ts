// Shared recognizer contract. Only local transcription (localChineseSpeech) is used:
// browsers' Web Speech API may send audio to a remote service, so it is never enabled here.
interface Result { isFinal: boolean; 0: {transcript: string} }
export interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: {results: ArrayLike<Result>}) => void) | null;
  onerror: ((event: {error: string}) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
