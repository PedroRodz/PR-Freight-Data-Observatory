/**
 * Labels and identity for transport modes, directions and places. Colors are CSS variables
 * (styles/tokens.css) so light/dark themes swap in one place. The three mode hues pass a
 * colour-vision-deficiency check for every pair; identity is ALSO always given as text.
 */
export const MODE_META = {
  maritime: { label: 'Maritime', long: 'Maritime (vessel)', colorVar: '--mode-maritime' },
  aerial: { label: 'Aerial', long: 'Aerial (air cargo)', colorVar: '--mode-aerial' },
  other: { label: 'Other', long: 'Other methods (value only)', colorVar: '--mode-other' },
};

export const DIRECTION_LABELS = {
  import: 'Imports to Puerto Rico',
  export: 'Exports from Puerto Rico',
};

export const PORT_KIND_LABELS = {
  seaport: 'Seaport',
  airport: 'Airport',
  island: 'Port not reported',
};

export const SCOPE_LABELS = {
  international: 'Foreign countries',
  domestic: 'U.S. mainland',
};

export const PARTNER_TYPE_LABELS = {
  country: 'Partner country',
  us_district: 'U.S. mainland customs district',
};

/** Read a CSS variable's current value (the map can't read CSS variables itself). */
export function cssVar(name, el = document.documentElement) {
  return getComputedStyle(el).getPropertyValue(name).trim();
}
