import type { CameraPin, FloorPlan } from '../../../types/portfolio';
import { useMediaUrl } from '../../../utils/imageProcessor';

interface KeyPlanOverlayProps {
  floorPlan?: FloorPlan;
  cameraPin?: CameraPin;
  preferThumb?: boolean;
  borderColor?: string;
  bgColor?: string;
  badgeColor?: string;
}

export function KeyPlanOverlay({
  floorPlan,
  cameraPin,
  preferThumb = false,
  borderColor = '#E6DDD4',
  bgColor = '#FFFFFF',
  badgeColor = '#6F665E',
}: KeyPlanOverlayProps) {
  const floorPlanUrl = useMediaUrl(floorPlan?.imageId, preferThumb);
  if (!floorPlan || !floorPlanUrl) return null;

  const pinVisible = cameraPin?.visible ?? false;
  const pinX = cameraPin?.x ?? 50;
  const pinY = cameraPin?.y ?? 50;
  const pinAngle = cameraPin?.angle ?? 0;

  return (
    <div
      style={{
        position: 'relative',
        width: '100%',
        height: '100%',
        backgroundColor: bgColor,
        border: `1px solid ${borderColor}`,
        borderRadius: 6,
        overflow: 'hidden',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      <img
        src={floorPlanUrl}
        alt={floorPlan.name}
        draggable={false}
        style={{
          width: '100%',
          height: '100%',
          objectFit: 'contain',
          display: 'block',
        }}
      />

      {pinVisible && (
        <div
          style={{
            position: 'absolute',
            left: `${pinX}%`,
            top: `${pinY}%`,
            width: 0,
            height: 0,
            pointerEvents: 'none',
          }}
        >
          <svg
            width="130"
            height="130"
            viewBox="-65 -65 130 130"
            style={{
              position: 'absolute',
              left: -65,
              top: -65,
              overflow: 'visible',
            }}
          >
            <g transform={`rotate(${pinAngle})`}>
              {/* View Cone (60-degree architectural FOV) */}
              <path
                d="M 0 0 L -28 -56 A 62 62 0 0 1 28 -56 Z"
                fill="rgba(239, 68, 68, 0.28)"
                stroke="rgba(239, 68, 68, 0.72)"
                strokeWidth="1.5"
              />
            </g>
            {/* Outer white ring & Red Dot */}
            <circle cx="0" cy="0" r="10" fill="#FFFFFF" stroke="#EF4444" strokeWidth="2.5" />
            <circle cx="0" cy="0" r="5.5" fill="#EF4444" />
          </svg>
        </div>
      )}

      {floorPlan.name && (
        <div
          style={{
            position: 'absolute',
            right: 10,
            bottom: 8,
            fontSize: 12,
            fontWeight: 600,
            letterSpacing: '0.12em',
            textTransform: 'uppercase',
            color: badgeColor,
            background: 'rgba(255,255,255,0.88)',
            padding: '2px 8px',
            borderRadius: 4,
          }}
        >
          {floorPlan.name}
        </div>
      )}
    </div>
  );
}
