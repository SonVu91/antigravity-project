import type { LabelText } from '../../../utils/labels';

interface LabelHeadingProps {
  label: LabelText;
  color: string;
  secondaryColor?: string;
  size?: 'sm' | 'md' | 'lg';
  suffix?: string;
}

export function LabelHeading({
  label,
  color,
  secondaryColor,
  size = 'md',
  suffix = '',
}: LabelHeadingProps) {
  const primarySize = size === 'lg' ? 18 : size === 'sm' ? 13 : 15;
  const secondarySize = size === 'lg' ? 12 : size === 'sm' ? 10 : 11;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
      <span
        style={{
          fontSize: primarySize,
          fontWeight: 700,
          letterSpacing: '0.16em',
          textTransform: 'uppercase',
          color,
          lineHeight: 1.25,
        }}
      >
        {label.primary}
        {suffix}
      </span>
      {label.secondary && (
        <span
          style={{
            fontSize: secondarySize,
            fontWeight: 400,
            letterSpacing: '0.18em',
            textTransform: 'uppercase',
            color: secondaryColor ?? color,
            opacity: 0.72,
            lineHeight: 1.2,
          }}
        >
          {label.secondary}
        </span>
      )}
    </div>
  );
}
