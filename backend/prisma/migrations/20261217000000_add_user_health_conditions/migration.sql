-- Additive migration: add health_conditions to user_profiles and health_condition match type.
ALTER TABLE user_profiles
    ADD COLUMN health_conditions TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[];

ALTER TYPE ingredient_match_type ADD VALUE IF NOT EXISTS 'health_condition';
