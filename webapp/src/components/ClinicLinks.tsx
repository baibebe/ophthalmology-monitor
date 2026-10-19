import type { Clinic } from "@/lib/types";

/** Кнопки перехода в 1 клик: Instagram и 2GIS. Показываются только при наличии проверенной ссылки. */
export default function ClinicLinks({ clinic, labels = false }: { clinic: Clinic; labels?: boolean }) {
  if (!clinic.instagram && !clinic.gis) return <span className="muted">—</span>;
  return (
    <span className="social">
      {clinic.instagram && (
        <a className="social-btn ig" href={clinic.instagram} target="_blank" rel="noopener noreferrer" title="Instagram" aria-label={`Instagram: ${clinic.name}`}>
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <rect x="3" y="3" width="18" height="18" rx="5" />
            <circle cx="12" cy="12" r="4" />
            <circle cx="17.5" cy="6.5" r="1" fill="currentColor" stroke="none" />
          </svg>
          {labels && <span>Instagram</span>}
        </a>
      )}
      {clinic.gis && (
        <a className="social-btn gis" href={clinic.gis} target="_blank" rel="noopener noreferrer" title="2GIS" aria-label={`2GIS: ${clinic.name}`}>
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <path d="M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12z" />
            <circle cx="12" cy="10" r="2.5" />
          </svg>
          {labels && <span>2GIS</span>}
        </a>
      )}
    </span>
  );
}
