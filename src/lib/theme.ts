export const THEMES = {
  LIGHT: "light",
  DARK: "dark",
  SYSTEM: "system",
} as const;

export type Theme = (typeof THEMES)[keyof typeof THEMES];

/** Navigation items with icons (lucide icon names) */
export const NAV_ITEMS = [
  { label: "Dashboard", href: "/",          icon: "LayoutDashboard" },
  { label: "Chat",      href: "/chat",      icon: "MessageSquare" },
  { label: "IDE",       href: "/ide",       icon: "Code2" },
  { label: "Agent",     href: "/agent",     icon: "ListTodo" },
  { label: "Materials", href: "/materials", icon: "Atom" },
  { label: "Sources",   href: "/sources",   icon: "BookOpen" },
  { label: "Projects",  href: "/projects",  icon: "KanbanSquare" },
  { label: "Comms",     href: "/comms",     icon: "Mail" },
  { label: "Analytics",   href: "/analytics",    icon: "BarChart3" },
  { label: "Fine-Tuning", href: "/fine-tuning",  icon: "Sparkles" },
  { label: "Settings",    href: "/settings",     icon: "Settings" },
] as const;

/**
 * Agent roles. `matue` is the default/general persona (WP-28): it classifies the message
 * and either answers directly or delegates to one of the three specialists below, with the
 * handoff shown in chat. Listed first so it is the default selection in the picker.
 */
export const AGENT_ROLES = [
  { id: "matue",              label: "Matue",              icon: "MessageCircle", color: "hsl(var(--role-matue))" },
  { id: "material-scientist", label: "Material Scientist", icon: "FlaskConical", color: "hsl(var(--role-scientist))" },
  { id: "developer",          label: "Developer",          icon: "Code2",        color: "hsl(var(--role-developer))" },
  { id: "project-manager",    label: "Project Manager",    icon: "ClipboardList", color: "hsl(var(--role-pm))" },
] as const;
