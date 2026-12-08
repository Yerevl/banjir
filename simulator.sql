create table public.simulated_telemetry (
  id bigserial not null,
  msg_id uuid not null,
  node_id character varying(50) not null,
  water_level_cm double precision not null,
  battery_pct double precision null,
  local_alarm_triggered boolean null default false,
  data_label character varying(20) not null default 'SIMULASI'::character varying,
  recorded_at timestamp with time zone not null,
  received_at timestamp with time zone null default now(),
  geom geometry null,
  rainfall_mm_per_hour double precision null default 0,
  constraint simulated_telemetry_pkey primary key (id),
  constraint simulated_telemetry_msg_id_key unique (msg_id)
) TABLESPACE pg_default;

create index IF not exists idx_sim_telemetry_geom on public.simulated_telemetry using gist (geom) TABLESPACE pg_default;

create index IF not exists idx_sim_telemetry_time on public.simulated_telemetry using btree (recorded_at desc) TABLESPACE pg_default;

create trigger trg_simulated_telemetry_alert
after INSERT
or
update on simulated_telemetry for EACH row
execute FUNCTION process_simulated_telemetry_alert ();