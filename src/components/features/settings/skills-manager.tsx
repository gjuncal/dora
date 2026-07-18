"use client";

import { useState, useEffect, useCallback } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger
} from "@/components/ui/dropdown-menu";
import { AGENT_ROLES } from "@/lib/theme";
import {
  listSkills,
  listSkillDrafts,
  createSkill,
  deleteSkill,
  promoteSkillDraft,
  rejectSkillDraft,
  type Skill,
} from "@/lib/cli/skills";
import { Check, ChevronDown, FileClock, Plus, Trash2, X, Zap } from "@/components/ui/pixel-icon";
import { cn } from "@/lib/utils";

export function SkillsManager() {
  const [selectedRole, setSelectedRole] = useState<(typeof AGENT_ROLES)[number]>(AGENT_ROLES[0]);
  const [skills, setSkills] = useState<Skill[]>([]);
  const [drafts, setDrafts] = useState<Skill[]>([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [actionError, setActionError] = useState("");

  // Form state
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [tools, setTools] = useState("");
  const [formError, setFormError] = useState("");

  const fetchSkills = useCallback(async (roleId: string) => {
    setLoading(true);
    try {
      const [activeResult, draftResult] = await Promise.all([
        listSkills(roleId),
        listSkillDrafts(roleId),
      ]);
      setSkills(activeResult);
      setDrafts(draftResult);
    } catch {
      setSkills([]);
      setDrafts([]);
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setActionError("");
    Promise.all([listSkills(selectedRole.id), listSkillDrafts(selectedRole.id)])
      .then(([activeResult, draftResult]) => {
        if (!cancelled) {
          setSkills(activeResult);
          setDrafts(draftResult);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setSkills([]);
          setDrafts([]);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedRole.id]);

  const handleCreate = async () => {
    if (!name.trim()) {
      setFormError("Name is required");
      return;
    }
    setFormError("");
    const toolsList = tools
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);
    const result = await createSkill(selectedRole.id, name.trim(), description.trim(), toolsList);
    if (result.success) {
      setName("");
      setDescription("");
      setTools("");
      setShowForm(false);
      await fetchSkills(selectedRole.id);
    } else {
      setFormError(result.error ?? "Failed to create skill");
    }
  };

  const handleDelete = async (skillId: string) => {
    await deleteSkill(selectedRole.id, skillId);
    await fetchSkills(selectedRole.id);
  };

  const handlePromote = async (skillId: string) => {
    setActionError("");
    const result = await promoteSkillDraft(selectedRole.id, skillId);
    if (!result.success) {
      setActionError(result.error ?? "Failed to promote draft");
    }
    await fetchSkills(selectedRole.id);
  };

  const handleReject = async (skillId: string) => {
    setActionError("");
    const result = await rejectSkillDraft(selectedRole.id, skillId);
    if (!result.success) {
      setActionError(result.error ?? "Failed to reject draft");
    }
    await fetchSkills(selectedRole.id);
  };

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle className="text-sm flex items-center gap-2">
            <Zap className="w-4 h-4 text-primary" />
            Agent Skills
          </CardTitle>
          <div className="flex items-center gap-2">
            <DropdownMenu>
              <DropdownMenuTrigger className="inline-flex items-center justify-center whitespace-nowrap rounded-none text-xs font-medium ring-offset-background transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 border border-input bg-background hover:bg-accent hover:text-accent-foreground h-8 px-3 gap-1">
                {selectedRole.label}
                <ChevronDown className="w-3 h-3" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                {AGENT_ROLES.map((role) => (
                  <DropdownMenuItem
                    key={role.id}
                    onClick={() => {
                      setLoading(true);
                      setSelectedRole(role);
                    }}
                    className={cn(selectedRole.id === role.id && "bg-accent/10")}
                  >
                    {role.label}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
            <Button
              variant="outline"
              size="sm"
              className="h-8 gap-1"
              onClick={() => setShowForm(!showForm)}
            >
              <Plus className="w-3 h-3" />
              Add
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {/* Create form */}
        {showForm && (
          <div className="border border-border rounded-none p-3 space-y-3 bg-muted/30">
            <div className="space-y-1.5">
              <Label className="text-xs">Skill Name</Label>
              <Input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. LAMMPS Expert"
                className="h-8 text-sm"
              />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">Description</Label>
              <Textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="What this skill enables the agent to do..."
                className="min-h-[60px] text-sm resize-none"
                rows={2}
              />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">Tools (comma-separated, optional)</Label>
              <Input
                value={tools}
                onChange={(e) => setTools(e.target.value)}
                placeholder="e.g. shell, file_read"
                className="h-8 text-sm"
              />
            </div>
            {formError && (
              <p className="text-xs text-destructive">{formError}</p>
            )}
            <div className="flex gap-2">
              <Button size="sm" className="h-7 text-xs" onClick={handleCreate}>
                Create Skill
              </Button>
              <Button
                size="sm"
                variant="ghost"
                className="h-7 text-xs"
                onClick={() => setShowForm(false)}
              >
                Cancel
              </Button>
            </div>
          </div>
        )}

        {actionError && <p className="text-xs text-destructive">{actionError}</p>}

        <Tabs defaultValue="active" className="gap-3">
          <TabsList>
            <TabsTrigger value="active">Active</TabsTrigger>
            <TabsTrigger value="drafts">
              Drafts
              {drafts.length > 0 && (
                <Badge variant="secondary" className="ml-1 h-4 px-1 text-xs">
                  {drafts.length}
                </Badge>
              )}
            </TabsTrigger>
          </TabsList>

          <TabsContent value="active">
            {loading ? (
              <p className="text-xs text-muted-foreground">Loading skills...</p>
            ) : skills.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                No active skills for {selectedRole.label}.
              </p>
            ) : (
              <div className="space-y-2">
                {skills.map((skill) => (
                  <div
                    key={skill.id}
                    className="flex items-start justify-between py-2 px-3 border border-border rounded-none"
                  >
                    <div className="space-y-0.5 min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-medium">{skill.name}</span>
                        <Badge variant="outline" className="text-xs h-4 px-1">
                          {skill.id}
                        </Badge>
                        {skill.source && (
                          <Badge variant="secondary" className="text-xs h-4 px-1">
                            {skill.source}
                          </Badge>
                        )}
                      </div>
                      {skill.description && (
                        <p className="text-xs text-muted-foreground line-clamp-2">
                          {skill.description}
                        </p>
                      )}
                      {skill.path && <p className="text-xs text-muted-foreground font-mono truncate">{skill.path}</p>}
                    </div>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="h-7 w-7 text-muted-foreground hover:text-destructive shrink-0"
                      onClick={() => handleDelete(skill.id)}
                    >
                      <Trash2 className="w-3 h-3" />
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </TabsContent>

          <TabsContent value="drafts">
            {loading ? (
              <p className="text-xs text-muted-foreground">Loading drafts...</p>
            ) : drafts.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                No draft skills for {selectedRole.label}.
              </p>
            ) : (
              <div className="space-y-2">
                {drafts.map((draft) => (
                  <div key={draft.id} className="py-2 px-3 border border-border rounded-none space-y-2">
                    <div className="flex items-start justify-between gap-3">
                      <div className="space-y-0.5 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <FileClock className="w-3.5 h-3.5 text-muted-foreground" />
                          <span className="text-sm font-medium">{draft.name}</span>
                          <Badge variant="outline" className="text-xs h-4 px-1">
                            {draft.id}
                          </Badge>
                        </div>
                        {draft.description && (
                          <p className="text-xs text-muted-foreground line-clamp-2">{draft.description}</p>
                        )}
                        {draft.path && <p className="text-xs text-muted-foreground font-mono truncate">{draft.path}</p>}
                      </div>
                      <div className="flex shrink-0 gap-1">
                        <Button
                          variant="outline"
                          size="icon-sm"
                          onClick={() => handlePromote(draft.id)}
                        >
                          <Check className="w-3 h-3" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          className="text-muted-foreground hover:text-destructive"
                          onClick={() => handleReject(draft.id)}
                        >
                          <X className="w-3 h-3" />
                        </Button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </TabsContent>
        </Tabs>
      </CardContent>
    </Card>
  );
}
