-- PRANA v4 — Supabase Database Setup
-- Run this in Supabase: Dashboard → SQL Editor → New Query → paste → Run

-- Messages (chat + coach history)
CREATE TABLE IF NOT EXISTS messages (
  id          UUID DEFAULT gen_random_uuid() PRIMARY KEY,
  user_id     TEXT NOT NULL,
  session_id  TEXT NOT NULL,
  role        TEXT NOT NULL CHECK (role IN ('user','assistant')),
  content     TEXT NOT NULL,
  intent      TEXT DEFAULT '',
  created_at  TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_messages_user_session ON messages(user_id, session_id);
CREATE INDEX IF NOT EXISTS idx_messages_created ON messages(created_at);

-- Profiles (fitness profile + coach plan + progress logs)
CREATE TABLE IF NOT EXISTS profiles (
  id           UUID DEFAULT gen_random_uuid() PRIMARY KEY,
  user_id      TEXT UNIQUE NOT NULL,
  profile_data JSONB DEFAULT '{}',
  updated_at   TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_profiles_user ON profiles(user_id);

-- Row Level Security
ALTER TABLE messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE profiles ENABLE ROW LEVEL SECURITY;

-- Policies — users see only their own data
DO $$ BEGIN
  CREATE POLICY "own_messages" ON messages FOR ALL USING (auth.uid()::text = user_id);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE POLICY "own_profile" ON profiles FOR ALL USING (auth.uid()::text = user_id);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Service role bypass (backend can read/write all)
DO $$ BEGIN
  CREATE POLICY "service_messages" ON messages FOR ALL TO service_role USING (true);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE POLICY "service_profiles" ON profiles FOR ALL TO service_role USING (true);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
