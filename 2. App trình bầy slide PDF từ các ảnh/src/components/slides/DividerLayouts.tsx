import type { PortfolioPage, ProjectSettings } from '../../types/portfolio';
import { useMediaUrl } from '../../utils/imageProcessor';
import { formatArchitecturalTitle } from '../../utils/labels';
import type { ResolvedPageContext } from '../../utils/pageInheritance';
import type { FontPairingConfig, ThemePalette } from '../../utils/themes';
import { ImageSlotFrame } from './parts/ImageSlotFrame';
import { InlineEditableText } from './parts/InlineEditableText';

export interface DividerLayoutProps {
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

export function DividerLayouts(props: DividerLayoutProps) {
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

  const formattedRoom = formatArchitecturalTitle(page.roomName || 'KHÔNG GIAN');
  const singleLineProjectName = (settings.projectName || '').replace(/\s+/g, ' ').trim();
  const logoUrl = useMediaUrl(settings.studioLogoId, preferThumb);
  const logoScale = Math.max(0.5, Math.min(2, settings.logoScale ?? 1));
  const compactLogoHeight = Math.round(36 * logoScale);
  const compactLogoMaxWidth = Math.round(160 * logoScale);

  const showBrandText =
    Boolean(settings.studioName?.trim()) && (!logoUrl || settings.showStudioNameWithLogo !== false);

  const renderBrandFooter = () => (
    <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
      {logoUrl && (
        <img
          src={logoUrl}
          alt={settings.studioName}
          style={{
            height: compactLogoHeight,
            maxWidth: compactLogoMaxWidth,
            objectFit: 'contain',
            display: 'block',
          }}
        />
      )}
      {showBrandText && <span>{settings.studioName}</span>}
    </div>
  );
  const sectionCode = String(Math.max(1, context.sectionIndex)).padStart(2, '0');
  const sectionLabel =
    settings.labelLanguage === 'en'
      ? `SECTION ${sectionCode}`
      : settings.labelLanguage === 'bilingual'
        ? `PHÂN KHU ${sectionCode} • SECTION ${sectionCode}`
        : `PHÂN KHU ${sectionCode}`;
  const pageNumberLabel = settings.showPageNumbers
    ? `${String(context.pageNumber).padStart(2, '0')} / ${String(context.totalPages).padStart(2, '0')}`
    : '';

  // DIVIDER 01: Horizontal Band (Classic luxury)
  if (page.layoutId === 'divider-1') {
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
        <div
          style={{
            position: 'absolute',
            inset: 42,
            border: `1px solid ${theme.borderDark}`,
            pointerEvents: 'none',
          }}
        />

        <div
          style={{
            position: 'absolute',
            top: 74,
            left: 104,
            right: 104,
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            fontSize: 15,
            letterSpacing: '0.24em',
            color: theme.mutedOnDark,
            textTransform: 'uppercase',
            zIndex: 2,
          }}
        >
          <span>{singleLineProjectName}</span>
          <span>{sectionLabel}</span>
        </div>

        <div
          style={{
            position: 'absolute',
            top: '50%',
            left: 0,
            right: 0,
            transform: 'translateY(-50%)',
            backgroundColor: theme.accent,
            color: theme.accentText,
            padding: '88px 104px',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 20,
            textAlign: 'center',
            zIndex: 2,
          }}
        >
          <span
            style={{
              fontSize: 16,
              letterSpacing: '0.32em',
              fontWeight: 600,
              opacity: 0.8,
              textTransform: 'uppercase',
            }}
          >
            {sectionLabel}
          </span>
          <h2
            style={{
              fontFamily: fonts.headingFamily,
              fontSize: 74,
              fontWeight: 700,
              letterSpacing: '0.1em',
              margin: 0,
              textTransform: 'uppercase',
            }}
          >
            <InlineEditableText
              value={formattedRoom}
              interactive={interactive}
              onChange={(v) => onUpdatePage?.({ roomName: v })}
            />
          </h2>
          {page.subTitle?.trim() && (
            <InlineEditableText
              value={page.subTitle}
              interactive={interactive}
              onChange={(v) => onUpdatePage?.({ subTitle: v })}
              style={{
                fontSize: 20,
                letterSpacing: '0.16em',
                opacity: 0.85,
                textTransform: 'uppercase',
              }}
            />
          )}
        </div>

        <div
          style={{
            position: 'absolute',
            bottom: 42,
            left: 104,
            right: 104,
            height: 112,
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            fontSize: 15,
            letterSpacing: '0.22em',
            color: theme.mutedOnDark,
            textTransform: 'uppercase',
            zIndex: 3,
          }}
        >
          {renderBrandFooter()}
          {pageNumberLabel && <span>{pageNumberLabel}</span>}
        </div>
      </div>
    );
  }

  // DIVIDER 02: Minimalist Numbered
  if (page.layoutId === 'divider-2') {
    return (
      <div
        style={{
          width: 1920,
          height: 1080,
          backgroundColor: theme.surfaceBg,
          color: theme.textOnLight,
          fontFamily: fonts.bodyFamily,
          position: 'relative',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          padding: '84px 120px',
          overflow: 'hidden',
        }}
      >
        {/* Oversized faint section number watermark */}
        <div
          style={{
            position: 'absolute',
            right: 110,
            top: '50%',
            transform: 'translateY(-54%)',
            fontFamily: fonts.headingFamily,
            fontSize: 440,
            fontWeight: 700,
            lineHeight: 1,
            color: theme.accent,
            opacity: 0.16,
            userSelect: 'none',
            pointerEvents: 'none',
          }}
        >
          {sectionCode}
        </div>

        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            fontSize: 15,
            letterSpacing: '0.24em',
            color: theme.mutedOnLight,
            textTransform: 'uppercase',
          }}
        >
          <span>{singleLineProjectName}</span>
          <span>{settings.investorName}</span>
        </div>

        <div style={{ position: 'relative', zIndex: 2, maxWidth: 1150, display: 'flex', flexDirection: 'column', gap: 26 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 24 }}>
            <span
              style={{
                fontFamily: fonts.headingFamily,
                fontSize: 30,
                fontWeight: 700,
                color: theme.accent,
                letterSpacing: '0.12em',
              }}
            >
              {sectionCode}
            </span>
            <div style={{ width: 120, height: 2, backgroundColor: theme.accent }} />
          </div>

          <h2
            style={{
              fontFamily: fonts.headingFamily,
              fontSize: 78,
              fontWeight: 700,
              lineHeight: 1.12,
              letterSpacing: '0.06em',
              textTransform: 'uppercase',
              margin: 0,
            }}
          >
            <InlineEditableText
              value={formattedRoom}
              interactive={interactive}
              onChange={(v) => onUpdatePage?.({ roomName: v })}
            />
          </h2>

          {page.subTitle?.trim() && (
            <InlineEditableText
              value={page.subTitle}
              interactive={interactive}
              onChange={(v) => onUpdatePage?.({ subTitle: v })}
              style={{
                fontSize: 22,
                letterSpacing: '0.12em',
                color: theme.mutedOnLight,
                textTransform: 'uppercase',
              }}
            />
          )}
        </div>

        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            paddingTop: 24,
            borderTop: `1px solid ${theme.borderLight}`,
            fontSize: 15,
            letterSpacing: '0.2em',
            color: theme.mutedOnLight,
            textTransform: 'uppercase',
          }}
        >
          {renderBrandFooter()}
          {pageNumberLabel && <span>{pageNumberLabel}</span>}
        </div>
      </div>
    );
  }

  // DIVIDER 03: Preview Strip (Left title + Right 3 auto/manual preview thumbnails)
  return (
    <div
      style={{
        width: 1920,
        height: 1080,
        background: theme.darkBgGradient,
        color: theme.textOnDark,
        fontFamily: fonts.bodyFamily,
        display: 'grid',
        gridTemplateColumns: 'minmax(0, 44%) minmax(0, 56%)',
        gridTemplateRows: 'minmax(0, 1fr)',
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          padding: '84px 80px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          borderRight: `1px solid ${theme.borderDark}`,
        }}
      >
        <span
          style={{
            fontSize: 15,
            letterSpacing: '0.28em',
            color: theme.accent,
            textTransform: 'uppercase',
            fontWeight: 600,
          }}
        >
          {sectionLabel}
        </span>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
          <div style={{ width: 68, height: 3, backgroundColor: theme.accent }} />
          <h2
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
              value={formattedRoom}
              interactive={interactive}
              onChange={(v) => onUpdatePage?.({ roomName: v })}
            />
          </h2>
          {page.subTitle?.trim() && (
            <InlineEditableText
              value={page.subTitle}
              interactive={interactive}
              onChange={(v) => onUpdatePage?.({ subTitle: v })}
              style={{
                fontSize: 19,
                letterSpacing: '0.14em',
                color: theme.mutedOnDark,
                textTransform: 'uppercase',
              }}
            />
          )}
        </div>

        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            fontSize: 15,
            letterSpacing: '0.2em',
            color: theme.mutedOnDark,
            textTransform: 'uppercase',
          }}
        >
          {renderBrandFooter()}
          {pageNumberLabel && <span>{pageNumberLabel}</span>}
        </div>
      </div>

      {/* 3 Preview Strip Thumbnails (auto-populated from section or manually overridden) */}
      <div
        style={{
          padding: 48,
          display: 'grid',
          gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
          gridTemplateRows: 'minmax(0, 1fr)',
          gap: 24,
          height: '100%',
          minHeight: 0,
          minWidth: 0,
        }}
      >
        {[0, 1, 2].map((idx) => (
          <div key={idx} style={{ height: '100%', minHeight: 0, minWidth: 0, borderRadius: 6, overflow: 'hidden' }}>
            <ImageSlotFrame
              slot={page.images[idx]}
              overrideImageId={context.dividerPreviewImageIds[idx]}
              slotIndex={idx}
              selected={selectedSlotIndex === idx}
              interactive={interactive}
              preferThumb={preferThumb}
              accentColor={theme.accent}
              bgColor="rgba(255,255,255,0.05)"
              placeholderLabel={`Preview ${idx + 1}`}
              onSelectSlot={onSelectSlot}
              onDropFile={onDropFile}
              onPanChange={onPanChange}
            />
          </div>
        ))}
      </div>
    </div>
  );
}
