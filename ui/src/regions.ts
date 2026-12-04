// Region filter options: each region, then the areas inside it. Mirrors places.SUBREGIONS in the API,
// which accepts either a region or an area as the `region` filter.
export const REGION_TREE: [region: string, areas: string[]][] = [
  ["Europe", ["UK & Ireland", "Western Europe", "Spain & Portugal", "Canaries & Atlantic islands", "Italy & Malta",
    "Greece, Cyprus & Turkey", "Balkans & Adriatic", "Central Europe", "Nordics & Baltics"]],
  ["Middle East & Africa", ["Middle East", "North Africa", "Sub-Saharan Africa & islands"]],
  ["Asia", ["South-East Asia", "East Asia", "South Asia & Maldives"]],
  ["North America", ["USA", "Canada"]],
  ["Caribbean & Latin America", ["Mexico & Caribbean", "Central & South America"]],
  ["Oceania", ["Australia & New Zealand"]],
];
