import { CircleDot, Layers, Mountain, PawPrint, PersonStanding, Shirt, Sparkles, Star, WandSparkles } from "lucide-react";

const CATEGORY_ICON = {
  appearance: Sparkles,
  clothing: Shirt,
  equipment: WandSparkles,
  pose: PersonStanding,
  scenery: Mountain,
  creature: PawPrint,
  custom: Star,
  other: Layers,
  untyped: CircleDot,
} as const;

export function TagTypeMark({ category, tone, className = "" }: { category: string; tone?: string; className?: string }) {
  const Icon = CATEGORY_ICON[category as keyof typeof CATEGORY_ICON] ?? CircleDot;
  return <Icon className={`tag-type-mark ${className}`.trim()} data-category={tone ?? category} aria-hidden="true" />;
}
