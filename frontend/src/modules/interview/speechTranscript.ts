// vosk-browser answers every audio chunk with exactly one `result` or `partialresult`,
// in order, and answers retrieveFinalResult() with one more `result`. Counting chunks is the
// only way to tell the flushed final result from an ordinary segment that was still queued.
export interface DecoderEvent { kind: 'partial' | 'result'; text: string }
export interface TranscriptUpdate { text: string; final: boolean; incomplete: boolean }

export class Transcript {
  private committed = '';
  private partial = '';
  private sent = 0;
  private received = 0;
  private finalAt = 0;

  get flushing() { return this.finalAt > 0; }

  /** One audio chunk was handed to the decoder. */
  chunk() { if (!this.flushing) this.sent++; }

  /** retrieveFinalResult() was requested after the last chunk. */
  flush() { if (!this.flushing) this.finalAt = this.sent + 1; }

  words() {
    return (this.committed + this.partial).replace(/([㐀-鿿])\s+(?=[㐀-鿿])/g, '$1');
  }

  receive(event: DecoderEvent): TranscriptUpdate {
    this.received++;
    if (event.kind === 'partial') {
      // An empty partial while flushing must not erase words that are about to be finalised.
      if (!(this.flushing && !event.text)) this.partial = event.text;
      return { text: this.words(), final: false, incomplete: false };
    }
    const final = this.flushing && this.received >= this.finalAt;
    if (!final && this.flushing && !event.text && this.partial) {
      // A queued segment emptied while flushing; the partial words are now unconfirmed.
      return { text: this.words(), final: false, incomplete: true };
    }
    if (final && !event.text && this.partial) {
      // The decoder dropped words it had shown; never promote the unconfirmed partial.
      return { text: this.words(), final: false, incomplete: true };
    }
    this.committed += event.text;
    this.partial = '';
    return { text: this.words(), final, incomplete: false };
  }
}

export const ANSWER_LIMIT = 8000;
export const ANSWER_OVER_LIMIT = '回答超过 8000 字，已保留完整草稿，请精简到 8000 字以内再提交。';

/** Combine the existing draft with spoken words without silently truncating either. */
export function joinVoiceAnswer(prefix: string, words: string) {
  const text = [prefix.trim(), words].filter(Boolean).join(' ');
  return { text, overflow: text.length > ANSWER_LIMIT };
}
