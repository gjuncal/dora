import type { ComponentType, SVGProps } from "react";
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  BracketsAngle,
  Bulletlist,
  Calendar,
  ChartBarBig,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ClipboardNote,
  Clock,
  Close,
  Cloud,
  CloudSun,
  Copy,
  Cpu,
  Download,
  Eye,
  FileText,
  Files,
  Folder,
  GitBranch,
  Globe,
  Grid3x3,
  Home,
  InfoBox,
  Loader,
  Mail,
  MailOpen,
  MapPin,
  Menu,
  Message,
  MessageText,
  Minus,
  Pencil,
  Play,
  Plus,
  Reload,
  Search,
  Send,
  Server,
  SettingsCog,
  Shield,
  Sparkle,
  Sparkles,
  Square,
  Star,
  Tablet,
  Terminal,
  TestTube,
  Trash,
  User,
  WarningDiamond,
  Zap,
} from "pixelarticons/react";

export type IconComponent = ComponentType<SVGProps<SVGSVGElement>>;

/**
 * lucide-react -> pixelarticons aliases (WP-36). Every export here matches the
 * lucide-react name it replaces, so call sites only need to swap the import
 * source (see the files migrated for WP-36) — JSX and className usage stay
 * identical. pixelarticons has no equivalent for a handful of lucide concepts
 * (sun/moon, laptop, atom, paperclip, trend arrows, kanban, layout-dashboard,
 * angle-bracket "code", circle-badged check/x/message); those are the closest
 * available icon instead, called out below for human review.
 */
export {
  BookOpen,
  Calendar,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  Cloud,
  Copy,
  Cpu,
  Download,
  Eye,
  FileText,
  Folder,
  GitBranch,
  Globe,
  Mail,
  MailOpen,
  MapPin,
  Menu,
  Minus,
  Pencil,
  Play,
  Plus,
  Search,
  Send,
  Server,
  Shield,
  Sparkle,
  Sparkles,
  Square,
  Terminal,
  TestTube,
  User,
  Zap,
};

// approximate matches — reviewed and accepted 2026-07-09, see doc-comment above
export const AlertTriangle = WarningDiamond;
export const Sun = CloudSun;
export const Moon = Star;
export const RotateCcw = Reload;
export const RefreshCw = Reload;
export const X = Close;
export const XIcon = Close;
export const CheckIcon = Check;
export const ChevronRightIcon = ChevronRight;
export const Laptop = Tablet;
export const Atom = Sparkle; // no orbit/atom glyph in pixelarticons
export const ListTodo = Bulletlist;
export const MessageSquare = Message;
export const MessageSquarePlus = Message;
export const MessageCircle = MessageText;
export const CheckCircle = Check;
export const CheckCircle2 = Check;
export const XCircle = Close;
export const TrendingUp = ArrowUp;
export const TrendingDown = ArrowDown;
export const Paperclip = Files;
export const Trash2 = Trash;
export const Loader2 = Loader;
export const BarChart3 = ChartBarBig;
export const ShieldCheck = Shield;
export const FileClock = Clock;
export const FlaskConical = TestTube;
export const TestTube2 = TestTube;
export const Code2 = BracketsAngle;
export const ClipboardList = ClipboardNote;
export const LayoutDashboard = Home;
export const KanbanSquare = Grid3x3;
export const Settings = SettingsCog;
export const Info = InfoBox;
export const ChartLine = ChartBarBig;
export const Clock3 = Clock;
export const File = FileText;
export const FileDiff = Files;
export const FolderOpen = Folder;
export const Table2 = Grid3x3;
export const Globe2 = Globe;

// generic name+size API for new WP-36/37 surfaces (empty-state, titlebar, etc.)
const ICON_MAP = {
  check: Check,
  close: Close,
  search: Search,
  download: Download,
  menu: Menu,
  mail: Mail,
  "mail-open": MailOpen,
  info: InfoBox,
  warning: WarningDiamond,
  clock: Clock,
  folder: Folder,
  "file-text": FileText,
  bulletlist: Bulletlist,
  message: Message,
  loader: Loader,
} satisfies Record<string, IconComponent>;

export type PixelIconName = keyof typeof ICON_MAP;

interface PixelIconProps extends SVGProps<SVGSVGElement> {
  name: PixelIconName;
  size?: 16 | 24;
}

export function PixelIcon({ name, size = 24, className, ...props }: PixelIconProps) {
  const Icon = ICON_MAP[name];
  return <Icon width={size} height={size} className={className} {...props} />;
}
