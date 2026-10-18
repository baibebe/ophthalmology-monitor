import type { Clinic } from "./types";

export interface Stats {
  clinics: number;
  regions: number;
  cities: number;
  doctors: number;
}

/** Сводка по уже отфильтрованным клиникам. Врачи — уникальные по всем клиникам выборки. */
export function computeStats(clinics: Clinic[], clinicDoctors: Record<string, number[]>): Stats {
  const regions = new Set<string>();
  const cities = new Set<string>();
  const doctors = new Set<number>();
  for (const c of clinics) {
    if (c.region) regions.add(c.region);
    if (c.city) cities.add(`${c.region}|${c.city}`);
    for (const n of clinicDoctors[c.index] ?? []) doctors.add(n);
  }
  return { clinics: clinics.length, regions: regions.size, cities: cities.size, doctors: doctors.size };
}
