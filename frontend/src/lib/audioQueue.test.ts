import { describe, expect, it } from "vitest";

import { clipBytes, createAudioQueue, createChunkAssembler, readAudioChunk, type AudioChunk, type PlayClip } from "@/lib/audioQueue";

const b64 = (s: string) => btoa(s);
const chunk = (turn_id: string, seq: number, text: string, last: boolean, filler = false): AudioChunk => ({ turn_id, seq, mime: "audio/wav", data_b64: b64(text), last, filler });
const text = (bytes: Uint8Array) => String.fromCharCode(...bytes);

describe("readAudioChunk", () => {
  it("reads a chunk", () => {
    expect(readAudioChunk({ turn_id: "t", seq: 0, mime: "audio/wav", data_b64: "AAAA", last: true })).toEqual({ turn_id: "t", seq: 0, mime: "audio/wav", data_b64: "AAAA", last: true, filler: false });
    expect(readAudioChunk({ turn_id: "t", seq: 2, mime: "audio/mpeg", data_b64: "", last: false, filler: true })?.filler).toBe(true);
  });

  it("refuses a chunk with a missing or wrong field", () => {
    for (const bad of [{}, { turn_id: "t", seq: "0", mime: "a", data_b64: "", last: true }, { turn_id: "t", seq: -1, mime: "a", data_b64: "", last: true }, { turn_id: "t", seq: 0.5, mime: "a", data_b64: "", last: true }, { turn_id: "t", seq: 0, mime: "a", data_b64: "", last: "yes" }, { seq: 0, mime: "a", data_b64: "", last: true }]) {
      expect(readAudioChunk(bad)).toBeNull();
    }
  });
});

describe("createChunkAssembler", () => {
  it("gives the clip when the last piece is in", () => {
    const a = createChunkAssembler();
    a.setTurn("t1");
    expect(a.add(chunk("t1", 0, "one ", false))).toBeNull();
    expect(a.add(chunk("t1", 1, "two ", false))).toBeNull();
    const clip = a.add(chunk("t1", 2, "three", true));
    expect(clip?.turnId).toBe("t1");
    expect(text(clipBytes(clip!.parts))).toBe("one two three");
  });

  it("puts pieces that arrive out of order back in order", () => {
    const a = createChunkAssembler();
    a.setTurn("t1");
    expect(a.add(chunk("t1", 2, "c", true))).toBeNull();
    expect(a.add(chunk("t1", 0, "a", false))).toBeNull();
    expect(text(clipBytes(a.add(chunk("t1", 1, "b", false))!.parts))).toBe("abc");
  });

  it("counts a piece that arrives twice once", () => {
    const a = createChunkAssembler();
    a.setTurn("t1");
    a.add(chunk("t1", 0, "a", false));
    a.add(chunk("t1", 0, "X", false));
    expect(text(clipBytes(a.add(chunk("t1", 1, "b", true))!.parts))).toBe("ab");
  });

  it("drops the chunks of a stale turn", () => {
    const a = createChunkAssembler();
    expect(a.add(chunk("t1", 0, "a", true))).toBeNull(); // no turn is wanted yet
    a.setTurn("t2");
    expect(a.add(chunk("t1", 0, "a", true))).toBeNull();
    expect(a.add(chunk("t2", 0, "b", true))?.turnId).toBe("t2");
  });

  it("forgets a half-received reply when the turn changes", () => {
    const a = createChunkAssembler();
    a.setTurn("t1");
    a.add(chunk("t1", 0, "old ", false));
    a.setTurn("t2");
    a.setTurn("t1");
    expect(text(clipBytes(a.add(chunk("t1", 0, "new", true))!.parts))).toBe("new");
  });

  it("keeps the filler and the reply of one turn apart", () => {
    const a = createChunkAssembler();
    a.setTurn("t1");
    expect(a.add(chunk("t1", 0, "re", false))).toBeNull();
    const filler = a.add(chunk("t1", 0, "one moment", true, true));
    expect(filler?.filler).toBe(true);
    expect(text(clipBytes(filler!.parts))).toBe("one moment");
    const reply = a.add(chunk("t1", 1, "ply", true));
    expect(reply?.filler).toBe(false);
    expect(text(clipBytes(reply!.parts))).toBe("reply");
  });
});

describe("clipBytes", () => {
  it("joins pieces that were encoded one by one", () => {
    const raw = Uint8Array.from({ length: 700 }, (_, i) => i % 256);
    const parts = [raw.slice(0, 300), raw.slice(300, 600), raw.slice(600)].map((p) => btoa(String.fromCharCode(...p)));
    expect([...clipBytes(parts)]).toEqual([...raw]);
    expect(clipBytes([])).toHaveLength(0);
  });
});

/** A player the test finishes by hand. */
function fakePlayer() {
  const started: { said: string; finish: (played: boolean) => void; stopped: boolean }[] = [];
  const play: PlayClip = (bytes) => {
    let settle: (played: boolean) => void = () => undefined;
    const done = new Promise<boolean>((resolve) => {
      settle = resolve;
    });
    const entry = { said: text(bytes), finish: settle, stopped: false };
    started.push(entry);
    return { done, stop: () => { entry.stopped = true; } };
  };
  return { play, started };
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("createAudioQueue", () => {
  it("plays a reply and says when it finished", async () => {
    const p = fakePlayer();
    const done: [string, boolean][] = [];
    const q = createAudioQueue({ play: p.play, onDone: (id, played) => done.push([id, played]) });
    q.setTurn("t1");
    q.push(chunk("t1", 0, "hel", false));
    expect(p.started).toHaveLength(0); // nothing plays before the reply is whole
    q.push(chunk("t1", 1, "lo", true));
    expect(p.started.map((s) => s.said)).toEqual(["hello"]);
    expect(q.playing).toBe(true);
    p.started[0]!.finish(true);
    await tick();
    expect(done).toEqual([["t1", true]]);
    expect(q.playing).toBe(false);
  });

  it("plays the filler first, then the reply, and reports only the reply", async () => {
    const p = fakePlayer();
    const done: string[] = [];
    const q = createAudioQueue({ play: p.play, onDone: (id) => done.push(id) });
    q.setTurn("t1");
    q.push(chunk("t1", 0, "one moment", true, true));
    q.push(chunk("t1", 0, "the reply", true));
    expect(p.started.map((s) => s.said)).toEqual(["one moment"]);
    p.started[0]!.finish(true);
    await tick();
    expect(done).toEqual([]);
    expect(p.started.map((s) => s.said)).toEqual(["one moment", "the reply"]);
    p.started[1]!.finish(true);
    await tick();
    expect(done).toEqual(["t1"]);
  });

  it("drops a filler that arrives after the reply", () => {
    const p = fakePlayer();
    const q = createAudioQueue({ play: p.play, onDone: () => undefined });
    q.setTurn("t1");
    q.push(chunk("t1", 0, "the reply", true));
    q.push(chunk("t1", 0, "one moment", true, true));
    expect(p.started.map((s) => s.said)).toEqual(["the reply"]);
    expect(q.playing).toBe(true);
  });

  it("drops audio of a stale turn and stops it when a new turn starts", async () => {
    const p = fakePlayer();
    const done: string[] = [];
    const q = createAudioQueue({ play: p.play, onDone: (id) => done.push(id) });
    q.setTurn("t1");
    q.push(chunk("t1", 0, "old reply", true));
    q.setTurn("t2");
    expect(p.started[0]!.stopped).toBe(true);
    q.push(chunk("t1", 0, "old again", true)); // stale: dropped
    expect(p.started).toHaveLength(1);
    q.push(chunk("t2", 0, "new reply", true));
    expect(p.started.map((s) => s.said)).toEqual(["old reply", "new reply"]);
    p.started[0]!.finish(true); // the stopped clip settling late changes nothing
    await tick();
    expect(done).toEqual([]);
  });

  it("stop (barge-in) is silent: no playback_done for an interrupted reply", async () => {
    const p = fakePlayer();
    const done: string[] = [];
    const q = createAudioQueue({ play: p.play, onDone: (id) => done.push(id) });
    q.setTurn("t1");
    q.push(chunk("t1", 0, "long reply", true));
    q.stop();
    expect(p.started[0]!.stopped).toBe(true);
    expect(q.playing).toBe(false);
    p.started[0]!.finish(false);
    await tick();
    expect(done).toEqual([]);
  });

  it("reports a reply that could not play, so the browser's voice can say it", async () => {
    const done: [string, boolean][] = [];
    const q = createAudioQueue({
      play: () => {
        throw new Error("no audio here");
      },
      onDone: (id, played) => done.push([id, played]),
    });
    q.setTurn("t1");
    q.push(chunk("t1", 0, "reply", true));
    await tick();
    expect(done).toEqual([["t1", false]]);
  });

  it("keeps the same turn's audio when setTurn is called again with it", () => {
    const p = fakePlayer();
    const q = createAudioQueue({ play: p.play, onDone: () => undefined });
    q.setTurn("t1");
    q.push(chunk("t1", 0, "one moment", true, true));
    q.setTurn("t1");
    expect(p.started[0]!.stopped).toBe(false);
  });
});
