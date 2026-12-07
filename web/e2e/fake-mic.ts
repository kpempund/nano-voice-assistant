/** Init script: replaces the audio getUserMedia with a controllable destination stream. */
export function installFakeMic(): void {
  const w = window as unknown as {
    __nanoPlayFixture?: (url: string) => Promise<number>
  }
  const ac = new AudioContext()
  const dest = ac.createMediaStreamDestination()
  const md = navigator.mediaDevices
  const real = md.getUserMedia.bind(md)
  md.getUserMedia = async (constraints?: MediaStreamConstraints) => {
    if (constraints && constraints.audio && !constraints.video) {
      return new MediaStream(dest.stream.getAudioTracks().map((t) => t.clone()))
    }
    return real(constraints)
  }
  w.__nanoPlayFixture = async (url: string) => {
    await ac.resume()
    const buf = await ac.decodeAudioData(await (await fetch(url)).arrayBuffer())
    const src = ac.createBufferSource()
    src.buffer = buf
    src.connect(dest)
    src.start()
    return Math.round(buf.duration * 1000)
  }
}
