import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { IncidentPlan } from "../api/client";
import { formatINR } from "../utils/format";

export function WarRoomCharts({
  plan,
  completed,
}: {
  plan: IncidentPlan;
  completed: boolean;
}) {
  const accent = completed ? "#059669" : "#FF4F17";

  // 1. Donut: Affected vs Excluded vs Review (real counts)
  const donutData = [
    { name: completed ? "Returned" : "Affected", value: plan.affected_count, color: accent },
    { name: "Excluded", value: plan.excluded_count, color: "#C4BEB0" },
    ...(plan.review_count > 0
      ? [{ name: "Review", value: plan.review_count, color: "#D97706" }]
      : []),
  ].filter((d) => d.value > 0);

  // 2. Bar: Per-order Paid vs Correct (real rupees)
  const orderBars = plan.lines
    .filter((l) => l.disposition === "affected")
    .map((l) => ({
      order: l.order_number.replace("ORD-0", "#").replace("ORD-", "#"),
      paid: l.paid_paise / 100,
      correct: l.correct_total_paise / 100,
      diff: l.calculated_refund_paise / 100,
    }));

  // 3. Per-customer totals (real rupees)
  const custMap = new Map<string, number>();
  for (const l of plan.lines) {
    if (l.calculated_refund_paise <= 0) continue;
    const prev = custMap.get(l.customer_display_name) ?? 0;
    custMap.set(l.customer_display_name, prev + l.calculated_refund_paise);
  }
  const customerBars = Array.from(custMap.entries())
    .map(([name, paise]) => ({ name, amount: paise / 100 }))
    .sort((a, b) => b.amount - a.amount);

  return (
    <section aria-label="Refund analytics" className="grid gap-4 lg:grid-cols-3">
      {/* Donut chart */}
      <div className="card-soft rounded-3xl p-5">
        <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-[#5A5854]">
          Order Split
        </p>
        <div className="mt-2 h-48">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={donutData}
                dataKey="value"
                nameKey="name"
                innerRadius={52}
                outerRadius={76}
                paddingAngle={3}
                strokeWidth={0}
              >
                {donutData.map((entry) => (
                  <Cell key={entry.name} fill={entry.color} />
                ))}
              </Pie>
              <Tooltip
                formatter={(val: unknown) => [`${val} orders`, ""]}
                contentStyle={{
                  background: "#1A1A1C",
                  border: "none",
                  borderRadius: 12,
                  color: "#F4F2EE",
                  fontSize: 12,
                }}
                itemStyle={{ color: "#F4F2EE" }}
              />
            </PieChart>
          </ResponsiveContainer>
        </div>
        <div className="mt-1 flex flex-wrap justify-center gap-3 text-xs font-semibold text-[#1A1A1C]">
          {donutData.map((d) => (
            <span key={d.name} className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full" style={{ background: d.color }} />
              {d.name}: {d.value}
            </span>
          ))}
        </div>
      </div>

      {/* Paid vs Correct bar chart */}
      <div className="card-soft rounded-3xl p-5">
        <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-[#5A5854]">
          Paid vs Correct (₹)
        </p>
        {orderBars.length === 0 ? (
          <div className="flex h-48 items-center justify-center text-sm text-[#5A5854]">
            No overcharged orders
          </div>
        ) : (
          <div className="mt-2 h-48">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={orderBars} margin={{ top: 8, right: 6, left: -18, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(26,26,28,0.08)" vertical={false} />
                <XAxis dataKey="order" tick={{ fontSize: 11, fill: "#5A5854" }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fontSize: 11, fill: "#5A5854" }} axisLine={false} tickLine={false} />
                <Tooltip
                  formatter={(val: unknown, name: unknown) => [
                    formatINR(Math.round(Number(val) * 100)),
                    name === "paid" ? "Paid" : "Correct",
                  ]}
                  contentStyle={{
                    background: "#1A1A1C",
                    border: "none",
                    borderRadius: 12,
                    color: "#F4F2EE",
                    fontSize: 12,
                  }}
                  itemStyle={{ color: "#F4F2EE" }}
                />
                <Bar dataKey="paid" fill="#1A1A1C" radius={[6, 6, 0, 0]} maxBarSize={26} />
                <Bar dataKey="correct" fill="#059669" radius={[6, 6, 0, 0]} maxBarSize={26} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
        <div className="mt-1 flex justify-center gap-4 text-xs font-semibold text-[#1A1A1C]">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-[#1A1A1C]" />
            Paid
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-[#059669]" />
            Correct
          </span>
        </div>
      </div>

      {/* Per-customer refund bar chart */}
      <div className="card-soft rounded-3xl p-5">
        <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-[#5A5854]">
          Per Customer ({completed ? "Returned" : "Owed"})
        </p>
        {customerBars.length === 0 ? (
          <div className="flex h-48 items-center justify-center text-sm text-[#5A5854]">
            ₹0 to distribute
          </div>
        ) : (
          <div className="mt-2 h-48">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={customerBars}
                layout="vertical"
                margin={{ top: 4, right: 16, left: 6, bottom: 0 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(26,26,28,0.08)" horizontal={false} />
                <XAxis type="number" tick={{ fontSize: 11, fill: "#5A5854" }} axisLine={false} tickLine={false} />
                <YAxis
                  dataKey="name"
                  type="category"
                  width={68}
                  tick={{ fontSize: 11, fill: "#1A1A1C", fontWeight: 600 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  formatter={(val: unknown) => [
                    formatINR(Math.round(Number(val) * 100)),
                    completed ? "Returned" : "Owed",
                  ]}
                  contentStyle={{
                    background: "#1A1A1C",
                    border: "none",
                    borderRadius: 12,
                    color: "#F4F2EE",
                    fontSize: 12,
                  }}
                  itemStyle={{ color: "#F4F2EE" }}
                />
                <Bar dataKey="amount" fill={accent} radius={[0, 8, 8, 0]} maxBarSize={22} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>
    </section>
  );
}
