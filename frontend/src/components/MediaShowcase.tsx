import { useRef, useState } from 'react'
import { useAppExperience } from '../context/AppExperienceContext'
import { PlayIcon } from './Icons'

export function VideoPlayerCard({
  src,
  poster,
  title,
  eyebrow,
  description,
}: {
  src: string
  poster: string
  title: string
  eyebrow: string
  description: string
}) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [playing, setPlaying] = useState(false)
  const [muted, setMuted] = useState(true)
  const [progress, setProgress] = useState(0)
  const { triggerSound, openVideoModal } = useAppExperience()

  function togglePlay() {
    const el = videoRef.current
    if (!el) return
    triggerSound('click')
    if (el.paused) {
      void el.play()
      setPlaying(true)
    } else {
      el.pause()
      setPlaying(false)
    }
  }

  return (
    <article className="workspace-card video-card">
      <div className="section-title">
        <div>
          <p className="eyebrow">{eyebrow}</p>
          <h2>{title}</h2>
        </div>
        <button
          type="button"
          className="secondary-button"
          onClick={() => openVideoModal({ src, poster, title, subtitle: description })}
        >
          Expand theater
        </button>
      </div>
      <div className="video-stage">
        <video
          ref={videoRef}
          src={src}
          poster={poster}
          muted={muted}
          loop
          playsInline
          preload="metadata"
          onTimeUpdate={(event) => {
            const v = event.currentTarget
            if (v.duration > 0) setProgress((v.currentTime / v.duration) * 100)
          }}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onClick={togglePlay}
        />
        {!playing && (
          <button type="button" className="video-play-overlay" onClick={togglePlay} aria-label={`Play ${title}`}>
            <PlayIcon size={22} />
          </button>
        )}
      </div>
      <div className="video-controls">
        <button type="button" className="secondary-button" onClick={togglePlay}>
          {playing ? 'Pause' : 'Play'}
        </button>
        <div
          className="video-scrubber"
          role="slider"
          aria-label="Video playback progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(progress)}
          onClick={(event) => {
            const el = videoRef.current
            if (!el || !el.duration) return
            const rect = event.currentTarget.getBoundingClientRect()
            const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width))
            el.currentTime = ratio * el.duration
            setProgress(ratio * 100)
          }}
        >
          <div className="video-scrubber-fill" style={{ width: `${progress}%` }} />
        </div>
        <button
          type="button"
          className="secondary-button"
          onClick={() => {
            setMuted((prev) => !prev)
            triggerSound('click')
          }}
        >
          {muted ? 'Unmute' : 'Mute'}
        </button>
      </div>
      <p className="video-caption">{description}</p>
    </article>
  )
}

export function VideoTheaterModal() {
  const { videoModalUrl, closeVideoModal } = useAppExperience()
  if (!videoModalUrl) return null

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label={videoModalUrl.title} onClick={closeVideoModal}>
      <div className="modal-panel" onClick={(event) => event.stopPropagation()}>
        <div className="modal-head">
          <div>
            <p className="eyebrow">INTERACTIVE WALKTHROUGH</p>
            <h2>{videoModalUrl.title}</h2>
          </div>
          <button type="button" className="secondary-button" onClick={closeVideoModal}>
            Close
          </button>
        </div>
        <div className="modal-video-wrap">
          <video src={videoModalUrl.src} poster={videoModalUrl.poster} controls autoPlay loop playsInline />
        </div>
        <p className="modal-sub">{videoModalUrl.subtitle}</p>
      </div>
    </div>
  )
}
