import type { PortfolioPage, ProjectSettings } from '../../types/portfolio';
import { useMediaUrl } from '../../utils/imageProcessor';
import { formatArchitecturalTitle, getLabels } from '../../utils/labels';
import type { ResolvedPageContext } from '../../utils/pageInheritance';
import type { FontPairingConfig, ThemePalette } from '../../utils/themes';
import { ImageSlotFrame } from './parts/ImageSlotFrame';
import { InlineEditableText } from './parts/InlineEditableText';
import { KeyPlanOverlay } from './parts/KeyPlanOverlay';
import { LabelHeading } from './parts/LabelHeading';

export interface ContentLayoutProps {
  page: PortfolioPage;
  settings: ProjectSettings;
  context: ResolvedPageContext;
  theme: ThemePalette;
  fonts: FontPairingConfig;
  interactive?: boolean;
  preferThumb?: boolean;
  selectedSlotIndex?: number;
  onSelectSlot?: (idx: number) => void;
  onDropFile?: (idx: number, file: File) => void;
  onPanChange?: (idx: number, x: number, y: number) => void;
  onUpdatePage?: (patch: Partial<PortfolioPage>) => void;
}

export function ContentLayouts(props: ContentLayoutProps) {
  const {
    page,
    settings,
    context,
    theme,
    fonts,
    interactive,
    preferThumb,
    selectedSlotIndex = 0,
    onSelectSlot,
    onDropFile,
    onPanChange,
    onUpdatePage,
  } = props;

  const labels = getLabels(settings.labelLanguage).content;
  const formattedRoom = formatArchitecturalTitle(context.roomName || 'KHÔNG GIAN');
  const pageNumberLabel = settings.showPageNumbers
    ? `${String(context.pageNumber).padStart(2, '0')} / ${String(context.totalPages).padStart(2, '0')}`
    : '';
  const hasKeyPlan = settings.showFloorPlanBox && Boolean(context.floorPlan?.imageId);
  const swatches = page.materialSwatches ?? [];
  const hasMaterials = Boolean(page.materialNotes?.trim()) || swatches.length > 0;
  const pad = page.paddingMode === 'framed' ? 32 : 0;

  const logoUrl = useMediaUrl(settings.studioLogoId, preferThumb);
  const logoScale = Math.max(0.5, Math.min(2, settings.logoScale ?? 1));
  const compactLogoHeight = Math.round(34 * logoScale);
  const compactLogoMaxWidth = Math.round(145 * logoScale);
  const showBrandText =
    Boolean(settings.studioName?.trim()) && (!logoUrl || settings.showStudioNameWithLogo !== false);

  const slotBgForLightLayout = (slotIndex: number) => {
    const mode = page.images[slotIndex]?.fitMode ?? 'contain';
    return mode === 'contain' ? theme.surfaceBg : theme.darkBg;
  };

  const renderSwatchStrip = (onDark = false) => {
    if (swatches.length === 0) return null;
    return (
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
        {swatches.map((sw, idx) => (
          <div
            key={`${sw.hex}-${idx}`}
            title={`${sw.label} (${sw.hex})`}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              padding: '3px 8px 3px 4px',
              borderRadius: 999,
              backgroundColor: onDark ? 'rgba(255,255,255,0.1)' : theme.surfaceBg,
              border: `1px solid ${onDark ? 'rgba(255,255,255,0.2)' : theme.borderLight}`,
            }}
          >
            <span
              style={{
                width: 14,
                height: 14,
                borderRadius: '50%',
                backgroundColor: sw.hex,
                border: `1px solid ${onDark ? 'rgba(255,255,255,0.45)' : 'rgba(0,0,0,0.18)'}`,
                flexShrink: 0,
              }}
            />
            <span
              style={{
                fontSize: 12,
                fontWeight: 500,
                color: onDark ? 'rgba(255,255,255,0.9)' : theme.textOnLight,
                whiteSpace: 'nowrap',
              }}
            >
              {sw.label}
            </span>
          </div>
        ))}
      </div>
    );
  };

  // CONTENT 01: Sidebar Info (72% Render Left / 28% Info Right)
  if (page.layoutId === 'content-1') {
    return (
      <div
        style={{
          width: 1920,
          height: 1080,
          backgroundColor: theme.surfaceBg,
          fontFamily: fonts.bodyFamily,
          display: 'grid',
          gridTemplateColumns: 'minmax(0, 72%) minmax(0, 28%)',
          gridTemplateRows: 'minmax(0, 1fr)',
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            padding: pad,
            backgroundColor: theme.surfaceBg,
            height: '100%',
            minHeight: 0,
            minWidth: 0,
            overflow: 'hidden',
          }}
        >
          <ImageSlotFrame
            slot={page.images[0]}
            slotIndex={0}
            selected={selectedSlotIndex === 0}
            interactive={interactive}
            preferThumb={preferThumb}
            accentColor={theme.accent}
            bgColor={slotBgForLightLayout(0)}
            onSelectSlot={onSelectSlot}
            onDropFile={onDropFile}
            onPanChange={onPanChange}
          />
        </div>

        <aside
          style={{
            backgroundColor: theme.sidebarBg,
            color: theme.textOnLight,
            borderLeft: `1px solid ${theme.borderLight}`,
            padding: '54px 46px 44px',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            height: '100%',
            gap: 24,
          }}
        >
          <div style={{ display: 'flex', flexDirection: 'column', gap: 26, flex: 1, minHeight: 0 }}>
            {/* Top accent bar */}
            <div style={{ width: 52, height: 4, backgroundColor: theme.accent }} />

            {/* 1. Investor */}
            {context.investorName?.trim() && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8, paddingBottom: 20, borderBottom: `1px solid ${theme.borderLight}` }}>
                <LabelHeading label={labels.investor} color={theme.mutedOnLight} size="sm" />
                <div style={{ fontSize: 24, fontWeight: 600, color: theme.textOnLight }}>
                  <InlineEditableText
                    value={context.investorName}
                    interactive={interactive}
                    onChange={(v) => onUpdatePage?.({ customInvestorName: v })}
                  />
                </div>
              </div>
            )}

            {/* 2. Space / Room */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, paddingBottom: 20, borderBottom: `1px solid ${theme.borderLight}` }}>
              <LabelHeading label={labels.space} color={theme.mutedOnLight} size="sm" />
              <div
                style={{
                  fontFamily: fonts.headingFamily,
                  fontSize: 30,
                  fontWeight: 700,
                  letterSpacing: '0.04em',
                  color: theme.textOnLight,
                  lineHeight: 1.2,
                }}
              >
                <InlineEditableText
                  value={formattedRoom}
                  interactive={interactive}
                  onChange={(v) => onUpdatePage?.({ roomName: v, roomNameOverridden: true })}
                />
              </div>
            </div>

            {/* 3. Key Plan (auto-hidden when disabled or no floor plan) */}
            {hasKeyPlan && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12, flex: 1, minHeight: 220 }}>
                <LabelHeading label={labels.keyPlan} color={theme.mutedOnLight} size="sm" />
                <div style={{ flex: 1, minHeight: 190 }}>
                  <KeyPlanOverlay
                    floorPlan={context.floorPlan}
                    cameraPin={page.cameraPin}
                    preferThumb={preferThumb}
                    borderColor={theme.borderLight}
                    badgeColor={theme.mutedOnLight}
                  />
                </div>
              </div>
            )}

            {/* 4. Material Notes & Swatches (auto-hidden when empty) */}
            {hasMaterials && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10, paddingTop: 14, borderTop: `1px solid ${theme.borderLight}` }}>
                <LabelHeading label={labels.materialNotes} color={theme.mutedOnLight} size="sm" />
                {renderSwatchStrip(false)}
                {page.materialNotes?.trim() && (
                  <div style={{ fontSize: 15, lineHeight: 1.5, color: theme.mutedOnLight }}>
                    <InlineEditableText
                      value={page.materialNotes || ''}
                      multiline
                      interactive={interactive}
                      onChange={(v) => onUpdatePage?.({ materialNotes: v })}
                    />
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Footer Studio + Page Number */}
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: 12,
              paddingTop: 16,
              borderTop: `1px solid ${theme.borderLight}`,
              fontSize: 14,
              letterSpacing: '0.18em',
              color: theme.mutedOnLight,
              textTransform: 'uppercase',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
              {logoUrl && (
                <img
                  src={logoUrl}
                  alt={settings.studioName}
                  style={{
                    height: compactLogoHeight,
                    maxWidth: compactLogoMaxWidth,
                    objectFit: 'contain',
                    display: 'block',
                    flexShrink: 0,
                  }}
                />
              )}
              {showBrandText && (
                <span style={{ fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {settings.studioName}
                </span>
              )}
            </div>
            {pageNumberLabel && (
              <span style={{ fontWeight: 700, color: theme.textOnLight, flexShrink: 0 }}>{pageNumberLabel}</span>
            )}
          </div>
        </aside>
      </div>
    );
  }

  // CONTENT 02: Full-Bleed + Floating Glassmorphism Card
  if (page.layoutId === 'content-2') {
    return (
      <div
        style={{
          width: 1920,
          height: 1080,
          position: 'relative',
          backgroundColor: theme.darkBg,
          fontFamily: fonts.bodyFamily,
          overflow: 'hidden',
          padding: pad,
        }}
      >
        <div style={{ width: '100%', height: '100%', position: 'relative' }}>
          <ImageSlotFrame
            slot={page.images[0]}
            slotIndex={0}
            selected={selectedSlotIndex === 0}
            interactive={interactive}
            preferThumb={preferThumb}
            accentColor={theme.accent}
            bgColor={theme.darkBg}
            onSelectSlot={onSelectSlot}
            onDropFile={onDropFile}
            onPanChange={onPanChange}
          />
        </div>

        {/* Floating Glassmorphism Info Card */}
        <div
          style={{
            position: 'absolute',
            right: pad + 44,
            bottom: pad + 44,
            width: hasKeyPlan ? 580 : 440,
            background: theme.glassBg,
            border: `1px solid ${theme.glassBorder}`,
            backdropFilter: 'blur(16px)',
            borderRadius: 12,
            padding: '28px 32px',
            color: '#FFFFFF',
            display: 'flex',
            gap: 24,
            alignItems: 'stretch',
            boxShadow: '0 24px 48px rgba(0,0,0,0.35)',
          }}
        >
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: 14 }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <LabelHeading label={labels.space} color={theme.accent} size="sm" />
              <div
                style={{
                  fontFamily: fonts.headingFamily,
                  fontSize: 30,
                  fontWeight: 700,
                  letterSpacing: '0.04em',
                  lineHeight: 1.2,
                }}
              >
                <InlineEditableText
                  value={formattedRoom}
                  interactive={interactive}
                  onChange={(v) => onUpdatePage?.({ roomName: v, roomNameOverridden: true })}
                />
              </div>
            </div>

            {hasMaterials && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {renderSwatchStrip(true)}
                {page.materialNotes?.trim() && (
                  <div style={{ fontSize: 14, lineHeight: 1.5, color: 'rgba(255,255,255,0.82)' }}>
                    <InlineEditableText
                      value={page.materialNotes || ''}
                      multiline
                      interactive={interactive}
                      onChange={(v) => onUpdatePage?.({ materialNotes: v })}
                    />
                  </div>
                )}
              </div>
            )}

            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                paddingTop: 12,
                borderTop: '1px solid rgba(255,255,255,0.16)',
                fontSize: 14,
                color: 'rgba(255,255,255,0.82)',
              }}
            >
              <span>{context.investorName}</span>
              {pageNumberLabel && <span style={{ fontWeight: 700, color: theme.accent }}>{pageNumberLabel}</span>}
            </div>
          </div>

          {hasKeyPlan && (
            <div style={{ width: 200, minHeight: 150, flexShrink: 0 }}>
              <KeyPlanOverlay
                floorPlan={context.floorPlan}
                cameraPin={page.cameraPin}
                preferThumb={preferThumb}
                borderColor="rgba(255,255,255,0.22)"
                badgeColor="#1A1A1A"
              />
            </div>
          )}
        </div>
      </div>
    );
  }

  // Shared thin header/footer bar for 2-Image Split & 3-Image Gallery
  const renderHeaderBar = () => (
    <header
      style={{
        height: 76,
        padding: '0 44px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        borderBottom: `1px solid ${theme.borderLight}`,
        backgroundColor: theme.sidebarBg,
        color: theme.textOnLight,
        flexShrink: 0,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 20 }}>
        <div style={{ width: 32, height: 3, backgroundColor: theme.accent }} />
        <span
          style={{
            fontFamily: fonts.headingFamily,
            fontSize: 26,
            fontWeight: 700,
            letterSpacing: '0.06em',
            textTransform: 'uppercase',
          }}
        >
          <InlineEditableText
            value={formattedRoom}
            interactive={interactive}
            onChange={(v) => onUpdatePage?.({ roomName: v, roomNameOverridden: true })}
          />
        </span>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 28, fontSize: 15, color: theme.mutedOnLight }}>
        {context.investorName?.trim() && (
          <span>
            <strong style={{ color: theme.textOnLight, fontWeight: 600 }}>{labels.investor.primary}:</strong>{' '}
            {context.investorName}
          </span>
        )}
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          {logoUrl && (
            <img
              src={logoUrl}
              alt={settings.studioName}
              style={{
                height: Math.min(54, compactLogoHeight),
                maxWidth: compactLogoMaxWidth,
                objectFit: 'contain',
                display: 'block',
              }}
            />
          )}
          {showBrandText && (
            <span style={{ letterSpacing: '0.16em', textTransform: 'uppercase', fontWeight: 600 }}>
              {settings.studioName}
            </span>
          )}
        </div>
        {pageNumberLabel && (
          <span
            style={{
              fontWeight: 700,
              color: theme.textOnLight,
              paddingLeft: 18,
              borderLeft: `1px solid ${theme.borderLight}`,
            }}
          >
            {pageNumberLabel}
          </span>
        )}
      </div>
    </header>
  );

  const renderFooterNotes = () => {
    if (!hasMaterials) return null;
    return (
      <footer
        style={{
          padding: '12px 44px',
          borderTop: `1px solid ${theme.borderLight}`,
          backgroundColor: theme.sidebarBg,
          color: theme.mutedOnLight,
          display: 'flex',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 14,
          fontSize: 15,
          flexShrink: 0,
        }}
      >
        <span style={{ fontWeight: 700, letterSpacing: '0.14em', color: theme.textOnLight, textTransform: 'uppercase' }}>
          {labels.materialNotes.primary}:
        </span>
        {renderSwatchStrip(false)}
        {page.materialNotes?.trim() && (
          <InlineEditableText
            value={page.materialNotes || ''}
            interactive={interactive}
            onChange={(v) => onUpdatePage?.({ materialNotes: v })}
          />
        )}
      </footer>
    );
  };

  // CONTENT 03: 2-Image Split (50/50 or 65/35, horizontal or vertical)
  if (page.layoutId === 'content-3') {
    const isVertical = page.splitOrientation === 'vertical';
    const ratio = page.splitRatio === '65-35' ? 'minmax(0, 65fr) minmax(0, 35fr)' : 'minmax(0, 1fr) minmax(0, 1fr)';
    const gap = pad > 0 ? 22 : 8;

    return (
      <div
        style={{
          width: 1920,
          height: 1080,
          backgroundColor: theme.surfaceBg,
          fontFamily: fonts.bodyFamily,
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
        }}
      >
        {renderHeaderBar()}
        <div
          style={{
            flex: 1,
            minHeight: 0,
            minWidth: 0,
            padding: pad,
            display: 'grid',
            gridTemplateColumns: isVertical ? 'minmax(0, 1fr)' : ratio,
            gridTemplateRows: isVertical ? ratio : 'minmax(0, 1fr)',
            gap,
            overflow: 'hidden',
          }}
        >
          {[0, 1].map((idx) => (
            <ImageSlotFrame
              key={idx}
              slot={page.images[idx]}
              slotIndex={idx}
              selected={selectedSlotIndex === idx}
              interactive={interactive}
              preferThumb={preferThumb}
              accentColor={theme.accent}
              bgColor={slotBgForLightLayout(idx)}
              placeholderLabel={`Ảnh góc nhìn ${idx + 1}`}
              onSelectSlot={onSelectSlot}
              onDropFile={onDropFile}
              onPanChange={onPanChange}
            />
          ))}
        </div>
        {renderFooterNotes()}
      </div>
    );
  }

  // CONTENT 04: 3-Image Gallery (1 Main Left + 2 Stacked Right)
  const gap = pad > 0 ? 22 : 8;
  return (
    <div
      style={{
        width: 1920,
        height: 1080,
        backgroundColor: theme.surfaceBg,
        fontFamily: fonts.bodyFamily,
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
      }}
    >
      {renderHeaderBar()}
      <div
        style={{
          flex: 1,
          minHeight: 0,
          minWidth: 0,
          padding: pad,
          display: 'grid',
          gridTemplateColumns: 'minmax(0, 64fr) minmax(0, 36fr)',
          gridTemplateRows: 'minmax(0, 1fr)',
          gap,
          overflow: 'hidden',
        }}
      >
        <ImageSlotFrame
          slot={page.images[0]}
          slotIndex={0}
          selected={selectedSlotIndex === 0}
          interactive={interactive}
          preferThumb={preferThumb}
          accentColor={theme.accent}
          bgColor={slotBgForLightLayout(0)}
          placeholderLabel="Ảnh chính lớn"
          onSelectSlot={onSelectSlot}
          onDropFile={onDropFile}
          onPanChange={onPanChange}
        />
        <div
          style={{
            display: 'grid',
            gridTemplateRows: 'minmax(0, 1fr) minmax(0, 1fr)',
            gridTemplateColumns: 'minmax(0, 1fr)',
            gap,
            minHeight: 0,
            minWidth: 0,
            overflow: 'hidden',
          }}
        >
          {[1, 2].map((idx) => (
            <ImageSlotFrame
              key={idx}
              slot={page.images[idx]}
              slotIndex={idx}
              selected={selectedSlotIndex === idx}
              interactive={interactive}
              preferThumb={preferThumb}
              accentColor={theme.accent}
              bgColor={slotBgForLightLayout(idx)}
              placeholderLabel={`Ảnh chi tiết ${idx}`}
              onSelectSlot={onSelectSlot}
              onDropFile={onDropFile}
              onPanChange={onPanChange}
            />
          ))}
        </div>
      </div>
      {renderFooterNotes()}
    </div>
  );
}
