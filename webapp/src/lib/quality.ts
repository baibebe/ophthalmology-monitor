import { normalizeName } from "./normalize";
import type { Clinic, Dataset, Doctor } from "./types";

export interface QualityReport {
  multiClinicDoctors: { name: string; clinics: string[] }[];
  geoAnomalies: { name: string; cities: string[] }[];
  noContacts: Clinic[];
  missingCategories: { clinic: Clinic; missing: string[] }[];
  duplicates: { name: string; city: string; indices: string[] }[];
  doubtfulSources: { doctor: Doctor; flag: "50/50" | "не подтверждён" | "нет источника" }[];
}

const orgKey = (name: string, city: string) => `${normalizeName(name)}|${normalizeName(city)}`;

function groupDoctors(doctors: Doctor[]) {
  const map = new Map<string, Doctor[]>();
  for (const d of doctors) {
    const key = normalizeName(d.name);
    if (key) map.set(key, [...(map.get(key) ?? []), d]);
  }
  return map;
}

function sourceFlag(d: Doctor): QualityReport["doubtfulSources"][number]["flag"] | null {
  const status = d.status.toLowerCase();
  if (!d.source.trim()) return "нет источника";
  if (/50|частичн|сомнит|не\s*полност/.test(status)) return "50/50";
  if (!status || /не\s*подтв|нет|unverified/.test(status)) return "не подтверждён";
  return null;
}

export function buildQualityReport({ clinics, doctors }: Dataset): QualityReport {
  const byName = groupDoctors(doctors);

  // Филиалы одной организации в одном городе считаются одной организацией
  const multiClinicDoctors: QualityReport["multiClinicDoctors"] = [];
  const geoAnomalies: QualityReport["geoAnomalies"] = [];
  for (const rows of Array.from(byName.values())) {
    const orgs = new Map(rows.map((r) => [orgKey(r.clinic, r.city), r.clinic]));
    if (orgs.size >= 3) multiClinicDoctors.push({ name: rows[0].name, clinics: Array.from(orgs.values()) });
    const cities = new Map(rows.filter((r) => r.city).map((r) => [normalizeName(r.city), r.city]));
    if (cities.size > 1) geoAnomalies.push({ name: rows[0].name, cities: Array.from(cities.values()) });
  }

  // Телефон записан с пробелами/дефисами/скобками, поэтому считаем цифры, а не подряд идущие
  const hasContact = (s: string) => s.replace(/\D/g, "").length >= 7 || /@|https?:|www\.|\.(kz|com|ru|org)\b/i.test(s);
  const noContacts = clinics.filter((c) => !hasContact(c.contacts));

  const missingCategories = clinics
    .map((clinic) => ({
      clinic,
      missing: [
        !clinic.region && "Область",
        !clinic.city && "Город",
        !clinic.type && "Тип учреждения",
      ].filter(Boolean) as string[],
    }))
    .filter((x) => x.missing.length);

  const groups = new Map<string, Clinic[]>();
  for (const c of clinics) groups.set(orgKey(c.name, c.city), [...(groups.get(orgKey(c.name, c.city)) ?? []), c]);
  const duplicates = Array.from(groups.values())
    .filter((g) => g.length > 1)
    .map((g) => ({ name: g[0].name, city: g[0].city, indices: g.map((c) => c.index) }));

  const doubtfulSources = doctors.flatMap((doctor) => {
    const flag = sourceFlag(doctor);
    return flag ? [{ doctor, flag }] : [];
  });

  return { multiClinicDoctors, geoAnomalies, noContacts, missingCategories, duplicates, doubtfulSources };
}

export function buildStats({ clinics, doctors }: Dataset) {
  return {
    clinics: clinics.length,
    regions: new Set(clinics.map((c) => c.region).filter(Boolean)).size,
    cities: new Set(clinics.map((c) => normalizeName(c.city)).filter(Boolean)).size,
    doctors: groupDoctors(doctors).size,
  };
}
