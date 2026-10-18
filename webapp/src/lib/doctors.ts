import { normalizeName } from "./normalize";
import type { Doctor, DoctorProfile } from "./types";

const TITLE_RE = /д\.?\s?м\.?\s?н\.?|к\.?\s?м\.?\s?н\.?|проф(?:ессор)?\.?/gi;
const uniq = (xs: string[]) => Array.from(new Set(xs.filter(Boolean)));

/** Объединяет строки реестра по нормализованному ФИО; клиники одного врача собираются в places. */
export function buildProfiles(doctors: Doctor[]): DoctorProfile[] {
  const byId = new Map<string, DoctorProfile>();
  for (const d of doctors) {
    const id = normalizeName(d.name);
    if (!id) continue;
    let p = byId.get(id);
    if (!p) {
      p = { id, num: 0, name: d.name.replace(TITLE_RE, "").replace(/\s+/g, " ").replace(/^[\s,.]+|[\s,.]+$/g, ""), titles: [], specialties: [], experience: "", places: [] };
      byId.set(id, p);
    }
    p.titles.push(...(`${d.name} ${d.specialty}`.match(TITLE_RE) ?? []).map((t) => t.trim()));
    p.specialties.push(d.specialty);
    if (d.experience && d.experience.length > p.experience.length) p.experience = d.experience;
    const dup = p.places.some((x) => x.clinicIndex === d.clinicIndex && x.source === d.source);
    if (!dup) {
      p.places.push({
        clinicIndex: d.clinicIndex, clinic: d.clinic, city: d.city, address: d.address,
        specialty: d.specialty, experience: d.experience, status: d.status, source: d.source,
      });
    }
  }
  return Array.from(byId.values())
    .map((p) => ({ ...p, titles: uniq(p.titles), specialties: uniq(p.specialties) }))
    .sort((a, b) => a.name.localeCompare(b.name, "ru"))
    .map((p, num) => ({ ...p, num }));
}
