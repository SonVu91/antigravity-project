import type { PortfolioPage, ProjectSettings } from '../../types/portfolio';
import { formatArchitecturalTitle, getLabels } from '../../utils/labels';
import { useMediaUrl } from '../../utils/imageProcessor';
import type { FontPairingConfig, ThemePalette } from '../../utils/themes';
import { ImageSlotFrame } from './parts/ImageSlotFrame';
import { InlineEditableText } from './parts/InlineEditableText';
import { LabelHeading } from './parts/LabelHeading';

export interface CoverLayoutProps {
  page: PortfolioPage;
  settings: ProjectSettings;
  theme: ThemePalette;
  fonts: FontPairingConfig;
  interactive?: boolean;
  preferThumb?: boolean;
  selectedSlotIndex?: number;
  onSelectSlot?: (idx: number) => void;
  onDropFile?: (idx: number, file: File) => void;
  onPanChange?: (idx: number, x: number, y: number) => void;
  onUpdateSettings?: (patch: Partial<ProjectSettings>) => void;
  onUpdatePage?: (patch: Partial<PortfolioPage>) => void;
}

function StudioBadge({
  settings,
  color,
  mutedColor,
  preferThumb,
}: {
  settings: ProjectSettings;
  color: string;
  mutedColor: string;
  preferThumb?: boolean;
}) {
  const logoUrl = useMediaUrl(settings.studioLogoId, preferThumb);
  const metaParts = [settings.documentDate?.trim(), settings.documentCode?.trim()].filter(Boolean);

  return (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 18 }}>
        {logoUrl && (
          <img
            src={logoUrl}
            alt={settings.studioName}
            style={{ height: 48, maxWidth: 180, objectFit: 'contain' }}
          />
        )}
        {settings.studioName?.trim() && (
          <span
            style={{
              fontSize: 22,
              fontWeight: 700,
              letterSpacing: '0.24em',
              textTransform: 'uppercase',
              color,
            }}
          >
            {settings.studioName}
          </span>
        )}
      </div>
      {metaParts.length > 0 && (
        <span
          style={{
            fontSize: 16,
            letterSpacing: '0.18em',
            textTransform: 'uppercase',
            color: mutedColor,
          }}
        >
          {metaParts.join('  •  ')}
        </span>
      )}
    </div>
  );
}

export function CoverLayouts(props: CoverLayoutProps) {
  const {
    page,
    settings,
    theme,
    fonts,
    interactive,
    preferThumb,
    selectedSlotIndex = 0,
    onSelectSlot,
    onDropFile,
    onPanChange,
    onUpdateSettings,
    onUpdatePage,
  } = props;

  const labels = getLabels(settings.labelLanguage).cover;
  const metadataRows = [
    { key: 'investor', label: labels.investor, value: settings.investorName, field: 'investorName' as const },
    { key: 'location', label: labels.location, value: formatArchitecturalTitle(settings.address), field: 'address' as const },
    { key: 'scope', label: labels.scope, value: settings.scope, field: 'scope' as const },
  ].filter((r) => r.value?.trim());

  // COVER 01: Classic Band (Inherited & refined from sample)
  if (page.layoutId === 'cover-1') {
    return (
      <div
        style={{
          width: 1920,
          height: 1080,
          background: theme.darkBgGradient,
          color: theme.textOnDark,
          fontFamily: fonts.bodyFamily,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          position: 'relative',
          overflow: 'hidden',
        }}
      >
        {/* Subtle architectural frame lines */}
        <div
          style={{
            position: 'absolute',
            inset: 42,
            border: `1px solid ${theme.borderDark}`,
            pointerEvents: 'none',
          }}
        />

        {/* Top Header */}
        <div style={{ padding: '78px 110px 0', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span
            style={{
              fontSize: 15,
              letterSpacing: '0.32em',
              textTransform: 'uppercase',
              color: theme.accent,
              fontWeight: 600,
            }}
          >
            INTERIOR ARCHITECTURE PORTFOLIO
          </span>
          {page.subTitle?.trim() && (
            <InlineEditableText
              value={page.subTitle}
              interactive={interactive}
              onChange={(v) => onUpdatePage?.({ subTitle: v })}
              style={{
                fontSize: 15,
                letterSpacing: '0.2em',
                textTransform: 'uppercase',
                color: theme.mutedOnDark,
              }}
            />
          )}
        </div>

        {/* Center Accent Band */}
        <div
          style={{
            backgroundColor: theme.accent,
            color: theme.accentText,
            padding: '74px 110px',
            display: 'grid',
            gridTemplateColumns: '1.15fr 0.85fr',
            gap: 72,
            alignItems: 'center',
            position: 'relative',
            zIndex: 2,
          }}
        >
          <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
            <div style={{ width: 72, height: 3, backgroundColor: theme.accentText, opacity: 0.7 }} />
            <h1
              style={{
                fontFamily: fonts.headingFamily,
                fontSize: 64,
                fontWeight: 700,
                lineHeight: 1.15,
                letterSpacing: '0.06em',
                textTransform: 'uppercase',
                margin: 0,
              }}
            >
              <InlineEditableText
                value={settings.projectName}
                interactive={interactive}
                onChange={(v) => onUpdateSettings?.({ projectName: v })}
              />
            </h1>
          </div>

          <div
            style={{
              borderLeft: `1px solid ${theme.accentText}40`,
              paddingLeft: 54,
              display: 'flex',
              flexDirection: 'column',
              gap: 28,
            }}
          >
            {metadataRows.map((row) => (
              <div key={row.key} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                <LabelHeading
                  label={row.label}
                  color={theme.accentText}
                  secondaryColor={theme.accentText}
                  size="sm"
                  suffix=":"
                />
                <div style={{ fontSize: 28, fontWeight: 600, letterSpacing: '0.03em' }}>
                  <InlineEditableText
                    value={row.field === 'address' ? settings.address : row.value}
                    interactive={interactive}
                    onChange={(v) => onUpdateSettings?.({ [row.field]: v })}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Footer Studio Brand */}
        <div style={{ padding: '0 110px 76px', zIndex: 2 }}>
          <StudioBadge
            settings={settings}
            color={theme.textOnDark}
            mutedColor={theme.mutedOnDark}
            preferThumb={preferThumb}
          />
        </div>
      </div>
    );
  }

  // COVER 02: Full-Bleed Hero
  if (page.layoutId === 'cover-2') {
    return (
      <div
        style={{
          width: 1920,
          height: 1080,
          position: 'relative',
          overflow: 'hidden',
          backgroundColor: theme.darkBg,
          fontFamily: fonts.bodyFamily,
        }}
      >
        <div style={{ position: 'absolute', inset: 0 }}>
          <ImageSlotFrame
            slot={page.images[0]}
            slotIndex={0}
            selected={selectedSlotIndex === 0}
            interactive={interactive}
            preferThumb={preferThumb}
            accentColor={theme.accent}
            bgColor={theme.darkBg}
            placeholderLabel="Kéo thả ảnh bìa toàn màn hình"
            onSelectSlot={onSelectSlot}
            onDropFile={onDropFile}
            onPanChange={onPanChange}
          />
        </div>

        {/* Rich dark gradient scrim on left */}
        <div
          style={{
            position: 'absolute',
            inset: 0,
            background:
              'linear-gradient(90deg, rgba(10,10,10,0.88) 0%, rgba(10,10,10,0.68) 44%, rgba(10,10,10,0.12) 100%)',
            pointerEvents: 'none',
          }}
        />

        <div
          style={{
            position: 'relative',
            zIndex: 2,
            height: '100%',
            padding: '84px 104px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            color: '#FFFFFF',
            pointerEvents: 'none',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
            <div style={{ width: 48, height: 2, backgroundColor: theme.accent }} />
            <span style={{ fontSize: 15, letterSpacing: '0.28em', color: theme.accent, fontWeight: 600 }}>
              {page.subTitle?.trim() || 'INTERIOR DESIGN PROPOSAL'}
            </span>
          </div>

          <div style={{ maxWidth: 860, display: 'flex', flexDirection: 'column', gap: 36, pointerEvents: 'auto' }}>
            <h1
              style={{
                fontFamily: fonts.headingFamily,
                fontSize: 72,
                fontWeight: 700,
                lineHeight: 1.12,
                letterSpacing: '0.04em',
                textTransform: 'uppercase',
                margin: 0,
              }}
            >
              <InlineEditableText
                value={settings.projectName}
                interactive={interactive}
                onChange={(v) => onUpdateSettings?.({ projectName: v })}
              />
            </h1>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
                gap: 32,
                paddingTop: 28,
                borderTop: `1px solid ${theme.accent}66`,
              }}
            >
              {metadataRows.map((row) => (
                <div key={row.key} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <LabelHeading label={row.label} color={theme.accent} size="sm" />
                  <span style={{ fontSize: 24, fontWeight: 600, color: '#FFFFFF' }}>
                    <InlineEditableText
                      value={row.field === 'address' ? settings.address : row.value}
                      interactive={interactive}
                      onChange={(v) => onUpdateSettings?.({ [row.field]: v })}
                    />
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div style={{ pointerEvents: 'auto' }}>
            <StudioBadge
              settings={settings}
              color="#FFFFFF"
              mutedColor="rgba(255,255,255,0.75)"
              preferThumb={preferThumb}
            />
          </div>
        </div>
      </div>
    );
  }

  // COVER 03: Editorial Split (40% Minimalist Left / 60% Hero Render Right)
  return (
    <div
      style={{
        width: 1920,
        height: 1080,
        display: 'grid',
        gridTemplateColumns: '42% 58%',
        backgroundColor: theme.surfaceBg,
        color: theme.textOnLight,
        fontFamily: fonts.bodyFamily,
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          padding: '84px 76px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          borderRight: `1px solid ${theme.borderLight}`,
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div style={{ width: 56, height: 4, backgroundColor: theme.accent }} />
          <span
            style={{
              fontSize: 14,
              letterSpacing: '0.26em',
              textTransform: 'uppercase',
              color: theme.mutedOnLight,
              fontWeight: 600,
            }}
          >
            {page.subTitle?.trim() || 'PORTFOLIO'}
          </span>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 40 }}>
          <h1
            style={{
              fontFamily: fonts.headingFamily,
              fontSize: 58,
              fontWeight: 700,
              lineHeight: 1.16,
              letterSpacing: '0.03em',
              textTransform: 'uppercase',
              margin: 0,
              color: theme.textOnLight,
            }}
          >
            <InlineEditableText
              value={settings.projectName}
              interactive={interactive}
              onChange={(v) => onUpdateSettings?.({ projectName: v })}
            />
          </h1>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
            {metadataRows.map((row) => (
              <div
                key={row.key}
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 6,
                  paddingTop: 16,
                  borderTop: `1px solid ${theme.borderLight}`,
                }}
              >
                <LabelHeading
                  label={row.label}
                  color={theme.mutedOnLight}
                  secondaryColor={theme.mutedOnLight}
                  size="sm"
                />
                <span style={{ fontSize: 24, fontWeight: 600, color: theme.textOnLight }}>
                  <InlineEditableText
                    value={row.field === 'address' ? settings.address : row.value}
                    interactive={interactive}
                    onChange={(v) => onUpdateSettings?.({ [row.field]: v })}
                  />
                </span>
              </div>
            ))}
          </div>
        </div>

        <StudioBadge
          settings={settings}
          color={theme.textOnLight}
          mutedColor={theme.mutedOnLight}
          preferThumb={preferThumb}
        />
      </div>

      <div style={{ width: '100%', height: '100%' }}>
        <ImageSlotFrame
          slot={page.images[0]}
          slotIndex={0}
          selected={selectedSlotIndex === 0}
          interactive={interactive}
          preferThumb={preferThumb}
          accentColor={theme.accent}
          bgColor={theme.darkBg}
          placeholderLabel="Kéo thả ảnh phối cảnh bìa"
          onSelectSlot={onSelectSlot}
          onDropFile={onDropFile}
          onPanChange={onPanChange}
        />
      </div>
    </div>
  );
}
