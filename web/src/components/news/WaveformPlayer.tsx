import React, {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import { Pause, Play, Volume2 } from "lucide-react";
import { cn, formatSeconds } from "../../lib/format";

export interface WaveformHandle {
  togglePlay: () => void;
  pause: () => void;
}

interface WaveformPlayerProps {
  src: string | null;
  voiceName: string;
  engineLabel: string;
  statusLabel: string;
  statusTone: "neutral" | "ready" | "dirty";
  disabled?: boolean;
}

export const WaveformPlayer = forwardRef<WaveformHandle, WaveformPlayerProps>(
  function WaveformPlayer(
    { src, voiceName, engineLabel, statusLabel, statusTone, disabled },
    ref,
  ) {
    const audioRef = useRef<HTMLAudioElement | null>(null);
    const canvasRef = useRef<HTMLCanvasElement | null>(null);
    const rafRef = useRef<number | null>(null);

    const [peaks, setPeaks] = useState<number[]>([]);
    const [duration, setDuration] = useState(0);
    const [currentTime, setCurrentTime] = useState(0);
    const [playing, setPlaying] = useState(false);

    useEffect(() => {
      const a = audioRef.current;
      if (a) {
        a.pause();
        a.currentTime = 0;
      }
      setPlaying(false);
      setCurrentTime(0);
      setDuration(0);
      setPeaks([]);

      if (!src) return;
      let cancelled = false;
      fetch(`${src}${src.includes("?") ? "&" : "?"}peaks=true`)
        .then((r) => {
          if (!r.ok) throw new Error("Failed to load peaks");
          return r.json();
        })
        .then((data: { peaks?: number[]; seconds?: number }) => {
          if (cancelled) return;
          if (Array.isArray(data.peaks)) setPeaks(data.peaks);
          if (typeof data.seconds === "number" && data.seconds > 0) {
            setDuration(data.seconds);
          }
        })
        .catch(() => {
          // Audio element metadata provides fallback duration
        });
      return () => {
        cancelled = true;
      };
    }, [src]);

    const drawWaveform = useCallback(() => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      const dpr = window.devicePixelRatio || 1;
      const rect = canvas.getBoundingClientRect();
      const width = Math.max(120, Math.floor(rect.width));
      const height = Math.max(36, Math.floor(rect.height));
      if (canvas.width !== width * dpr || canvas.height !== height * dpr) {
        canvas.width = width * dpr;
        canvas.height = height * dpr;
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);

      const bars = peaks.length ? peaks : Array.from({ length: 64 }, (_, i) => 0.16 + ((i * 7) % 5) * 0.08);
      const count = bars.length;
      const totalDuration = duration || audioRef.current?.duration || 0;
      const cur = audioRef.current?.currentTime ?? currentTime;
      const ratio = totalDuration > 0 ? Math.min(1, Math.max(0, cur / totalDuration)) : 0;

      const style = getComputedStyle(document.documentElement);
      const activeColor = style.getPropertyValue("--accent").trim() || "#007aff";
      const idleColor = style.getPropertyValue("--edge-strong").trim() || "#c7c7cc";

      const gap = 2;
      const barWidth = Math.max(2, (width - gap * (count - 1)) / count);
      const step = width / count;

      bars.forEach((raw, idx) => {
        const amp = Math.min(1, Math.max(0.08, Number(raw) || 0.1));
        const h = Math.max(4, amp * (height - 8));
        const x = idx * step;
        const y = (height - h) / 2;
        const played = idx / count <= ratio;
        ctx.fillStyle = src && played && (cur > 0 || playing) ? activeColor : idleColor;
        ctx.globalAlpha = peaks.length ? (src && played ? 0.95 : 0.45) : 0.28;
        ctx.beginPath();
        ctx.roundRect(x, y, Math.min(barWidth, step - 1), h, 2);
        ctx.fill();
      });
      ctx.globalAlpha = 1;
    }, [currentTime, duration, peaks, playing, src]);

    useEffect(() => {
      drawWaveform();
    }, [drawWaveform]);

    useEffect(() => {
      const tick = () => {
        if (audioRef.current) {
          setCurrentTime(audioRef.current.currentTime);
        }
        drawWaveform();
        if (playing) {
          rafRef.current = window.requestAnimationFrame(tick);
        }
      };
      if (playing) {
        rafRef.current = window.requestAnimationFrame(tick);
      }
      return () => {
        if (rafRef.current !== null) window.cancelAnimationFrame(rafRef.current);
      };
    }, [drawWaveform, playing]);

    useEffect(() => {
      const onResize = () => drawWaveform();
      window.addEventListener("resize", onResize);
      return () => window.removeEventListener("resize", onResize);
    }, [drawWaveform]);

    const togglePlay = useCallback(() => {
      const a = audioRef.current;
      if (!a || !src || disabled) return;
      if (a.paused) {
        void a.play().catch(() => {});
      } else {
        a.pause();
      }
    }, [disabled, src]);

    const pause = useCallback(() => {
      audioRef.current?.pause();
    }, []);

    useImperativeHandle(ref, () => ({ togglePlay, pause }), [pause, togglePlay]);

    const handleCanvasClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
      const a = audioRef.current;
      const total = duration || a?.duration || 0;
      if (!a || !src || !total) return;
      const rect = e.currentTarget.getBoundingClientRect();
      const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
      a.currentTime = ratio * total;
      setCurrentTime(a.currentTime);
      drawWaveform();
    };

    const toneCls =
      statusTone === "ready"
        ? "bg-[var(--green-soft)] text-[var(--green)]"
        : statusTone === "dirty"
          ? "bg-[var(--amber-soft)] text-[var(--amber)]"
          : "bg-[var(--surface-sub)] text-[var(--muted)]";

    return (
      <div className="apple-subcard p-3.5">
        <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Volume2 className="h-3.5 w-3.5 text-[var(--accent-text)]" />
            <span className="text-[12.5px] font-semibold text-[var(--ink)]">{voiceName}</span>
            <span className="rounded-full border border-[var(--edge)] bg-[var(--surface)] px-2 py-0.5 text-[10.5px] font-medium text-[var(--muted)]">
              {engineLabel}
            </span>
          </div>
          <span className={cn("rounded-full px-2 py-0.5 text-[11px] font-semibold", toneCls)}>
            {statusLabel}
          </span>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            disabled={!src || disabled}
            onClick={togglePlay}
            aria-label={playing ? "暂停试听" : "播放试听"}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-white shadow-sm transition hover:bg-[var(--accent-hover)] disabled:opacity-40"
          >
            {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4 translate-x-[1px]" />}
          </button>

          <canvas
            ref={canvasRef}
            onClick={handleCanvasClick}
            title={src ? "点击波形任意位置跳转" : "尚未生成配音"}
            className={cn("h-10 min-w-0 flex-1", src ? "cursor-pointer" : "opacity-60")}
          />

          <div className="shrink-0 font-mono text-[11.5px] text-[var(--muted)] tabular-nums">
            {formatSeconds(currentTime)} / {formatSeconds(duration)}
          </div>
        </div>

        <audio
          ref={audioRef}
          src={src || undefined}
          preload="none"
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => {
            setPlaying(false);
            setCurrentTime(0);
          }}
          onLoadedMetadata={() => {
            if (audioRef.current && Number.isFinite(audioRef.current.duration) && !duration) {
              setDuration(audioRef.current.duration);
            }
          }}
        />
      </div>
    );
  },
);
