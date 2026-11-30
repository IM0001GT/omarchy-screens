-- A model of Hyprland 0.56.2 monitor-rule resolution, for tests only.
--
-- It follows three pieces of the Hyprland source:
--   hlMonitor (src/config/lua/bindings/LuaBindingsConfigRules.cpp):
--     a rule whose output string matches an existing rule starts from that
--     rule's fields, then applies the new ones (fields merge).
--   CMonitorRuleManager::add (src/config/shared/monitor/MonitorRuleManager.cpp):
--     erase every rule with the same output string, then append.
--   CMonitorRuleManager::get: walk the rules from the last one; the first
--     whose selector matches wins. desc: is a prefix match on the
--     description, anything else must equal the connector. When none match,
--     use the first rule with an empty output.
--
-- Usage: lua hypr_rules_model.lua <file.lua>... -- NAME=DESCRIPTION...
-- Prints one line per display: NAME <tab> field=value,... (sorted).

local rules = {}

local function add(rule)
  local merged = {}
  for i = #rules, 1, -1 do
    if rules[i].output == rule.output then
      for k, v in pairs(rules[i]) do merged[k] = v end
      table.remove(rules, i)
    end
  end
  for k, v in pairs(rule) do merged[k] = v end
  rules[#rules + 1] = merged
end

local function matches(selector, name, desc)
  if selector:sub(1, 5) == "desc:" then
    local want = selector:sub(6):gsub("^%s+", ""):gsub("%s+$", "")
    return want ~= "" and desc:sub(1, #want) == want
  end
  return selector ~= "" and selector == name
end

local function get(name, desc)
  for i = #rules, 1, -1 do
    if matches(rules[i].output, name, desc) then return rules[i] end
  end
  for _, r in ipairs(rules) do
    if r.output == "" then return r end
  end
  return nil
end

hl = {
  monitor = function(t) add(t) end,
  env = function() end,
  config = function() end,
  workspace_rule = function() end,
}

local files, displays, after_sep = {}, {}, false
for _, a in ipairs(arg) do
  if a == "--" then
    after_sep = true
  elseif after_sep then
    local name, desc = a:match("^([^=]+)=(.*)$")
    displays[#displays + 1] = { name = name, desc = desc }
  else
    files[#files + 1] = a
  end
end

for _, f in ipairs(files) do dofile(f) end

for _, d in ipairs(displays) do
  local r = get(d.name, d.desc)
  local parts = {}
  if r then
    for k, v in pairs(r) do parts[#parts + 1] = k .. "=" .. tostring(v) end
    table.sort(parts)
  end
  print(d.name .. "\t" .. table.concat(parts, ","))
end
