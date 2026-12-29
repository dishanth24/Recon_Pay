import {
  Cpu,
  Lamp,
  Pill,
  Shirt,
  ShoppingBasket,
  Tag,
  Utensils,
} from "lucide-react";

export const CATEGORIES = [
  "All",
  "Grocery",
  "Electronics",
  "Restaurant",
  "Pharmacy",
  "Fashion",
  "Home",
] as const;

export function CategoryIcon({
  category,
  className = "h-4 w-4",
}: {
  category: string;
  className?: string;
}) {
  switch (category) {
    case "Grocery":
      return <ShoppingBasket className={className} />;
    case "Electronics":
      return <Cpu className={className} />;
    case "Restaurant":
      return <Utensils className={className} />;
    case "Pharmacy":
      return <Pill className={className} />;
    case "Fashion":
      return <Shirt className={className} />;
    case "Home":
      return <Lamp className={className} />;
    default:
      return <Tag className={className} />;
  }
}
