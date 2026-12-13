/**
 * Module 5 — Customer 360: unified profile list (responsive card grid).
 */

import { useState } from "react";
import { Link } from "react-router-dom";
import { listProfiles } from "../api/services";
import { useApi } from "../hooks/useApi";
import { useDebouncedValue } from "../hooks/useDebouncedValue";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  LoadingBlock,
  ProfileStatusBadge,
  SearchInput,
  Skeleton,
  TablePager,
  formatDateTime,
} from "../components/ui/primitives";
import { IconArrowRight, IconLayers, IconProfile, IconReview } from "../components/layout/icons";

const PAGE_SIZE = 12;

export function ProfileListPage() {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("active");
  const [offset, setOffset] = useState(0);
  // Debounce the query term so typing fires one request, not one per keystroke.
  const debouncedSearch = useDebouncedValue(search);

  const profiles = useApi(
    () => listProfiles({ limit: PAGE_SIZE, offset, status, q: debouncedSearch || undefined }),
    [offset, status, debouncedSearch],
  );

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Customer 360</h1>
          <div className="page-subtitle">
            Unified customer profiles created from accepted matches. Every profile is traceable to
            its contributing source records and per-field provenance.
          </div>
        </div>
        <div className="page-actions">
          <Link to="/reviews" className="btn btn-secondary">
            <IconReview size={14} /> Accept matches to create profiles
          </Link>
        </div>
      </div>

      <Card>
        <div className="card-pad" style={{ paddingBottom: 0 }}>
          <div className="filter-bar" style={{ marginBottom: 4 }}>
            <SearchInput
              value={search}
              onChange={(value) => {
                setSearch(value);
                setOffset(0);
              }}
              placeholder="Search unified customers by name…"
              ariaLabel="Search profiles"
            />
            <select
              className="select"
              value={status}
              aria-label="Profile status filter"
              onChange={(event) => {
                setStatus(event.target.value);
                setOffset(0);
              }}
            >
              <option value="active">Active profiles</option>
              <option value="superseded">Superseded (merge history)</option>
              <option value="all">All</option>
            </select>
            {profiles.data ? (
              <span className="text-muted" style={{ fontSize: 12.5, marginLeft: "auto" }}>
                <span className="num">{profiles.data.total}</span> profile{profiles.data.total === 1 ? "" : "s"}
              </span>
            ) : null}
          </div>
        </div>

        {profiles.loading && !profiles.data ? (
          <div className="card-pad">
            <div className="profile-grid">
              {[0, 1, 2, 3].map((index) => (
                <Skeleton key={index} height={130} style={{ borderRadius: 14 }} />
              ))}
            </div>
          </div>
        ) : profiles.loading ? (
          <LoadingBlock />
        ) : profiles.error ? (
          <div className="card-pad">
            <ErrorState error={profiles.error} onRetry={profiles.reload} />
          </div>
        ) : profiles.data && profiles.data.profiles.length === 0 ? (
          <EmptyState
            icon={<IconProfile size={22} />}
            title="No unified customer profiles yet"
            hint="Profiles are created when a reviewer accepts a match in the Review Queue."
            action={
              <Link to="/reviews" className="btn btn-primary btn-sm">
                Open review queue <IconArrowRight size={13} />
              </Link>
            }
          />
        ) : profiles.data ? (
          <>
            <div className="card-pad">
              <div className="profile-grid">
                {profiles.data.profiles.map((profile) => (
                  <Link key={profile.id} to={`/profiles/${profile.id}`} className="card profile-card">
                    <div style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
                      <span className="profile-avatar">{initials(profile.canonical_name)}</span>
                      <div style={{ minWidth: 0, flex: 1 }}>
                        <div className="profile-name">{profile.canonical_name}</div>
                        <div className="profile-meta mono">profile #{profile.id}</div>
                      </div>
                    </div>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                      <Badge kind="teal">
                        <IconLayers size={11} /> {profile.member_count} record{profile.member_count === 1 ? "" : "s"}
                      </Badge>
                      <ProfileStatusBadge status={profile.status} />
                    </div>
                    <div className="profile-meta" style={{ marginTop: "auto" }}>
                      <span>Anchor: <span className="mono">{profile.anchor_identifier ?? "—"}</span></span>
                    </div>
                    <div className="profile-meta">
                      <span>Created {formatDateTime(profile.created_at)}</span>
                      {profile.updated_at ? <span> · updated {formatDateTime(profile.updated_at)}</span> : null}
                    </div>
                  </Link>
                ))}
              </div>
            </div>
            <TablePager total={profiles.data.total} limit={PAGE_SIZE} offset={offset} onPage={setOffset} />
          </>
        ) : null}
      </Card>
    </div>
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).slice(0, 2);
  const result = parts.map((part) => part[0]?.toUpperCase() ?? "").join("");
  return result || "C";
}
