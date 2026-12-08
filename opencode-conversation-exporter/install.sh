#!/bin/bash
# OpenCode Conversation Exporter - Installation Script
set -e

echo "Installing OpenCode Conversation Exporter..."

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPENCODE_CONFIG_DIR="$HOME/.config/opencode"
SKILLS_DIR="$OPENCODE_CONFIG_DIR/skills"
PLUGINS_DIR="$OPENCODE_CONFIG_DIR/plugins"
TARGET_DIR="$SKILLS_DIR/opencode-export"
CONFIG_FILE="$OPENCODE_CONFIG_DIR/conversation-export-config.json"
BACKUP_DIR="$OPENCODE_CONFIG_DIR/backups"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)

mkdir -p "$TARGET_DIR/scripts"
mkdir -p "$PLUGINS_DIR"
mkdir -p "$BACKUP_DIR"

if [ -d "$TARGET_DIR" ]; then
  cp -R "$TARGET_DIR" "$BACKUP_DIR/opencode-export.backup_$TIMESTAMP"
  echo "Backed up existing skill to $BACKUP_DIR/opencode-export.backup_$TIMESTAMP"
fi

if [ -f "$CONFIG_FILE" ]; then
  cp "$CONFIG_FILE" "$BACKUP_DIR/conversation-export-config.json.backup_$TIMESTAMP"
  echo "Backed up existing config to $BACKUP_DIR/conversation-export-config.json.backup_$TIMESTAMP"
fi

cp "$SCRIPT_DIR/SKILL.md" "$TARGET_DIR/SKILL.md"
cp "$SCRIPT_DIR/scripts/export_opencode_session.py" "$TARGET_DIR/scripts/export_opencode_session.py"
chmod +x "$TARGET_DIR/scripts/export_opencode_session.py"

# Install the auto-export plugin (listens for end-of-turn events, debounces, runs the script)
if [ -f "$SCRIPT_DIR/plugins/opencode-export.js" ]; then
  cp "$SCRIPT_DIR/plugins/opencode-export.js" "$PLUGINS_DIR/opencode-export.js"
  echo "Installed auto-export plugin to $PLUGINS_DIR/opencode-export.js"
fi

if [ ! -f "$CONFIG_FILE" ]; then
  if [ -f "$SCRIPT_DIR/config.example.json" ]; then
    cp "$SCRIPT_DIR/config.example.json" "$CONFIG_FILE"
  else
    cat > "$CONFIG_FILE" << 'CONFIG'
{
  "user_name": "You",
  "assistant_name": "OpenCode",
  "user_emoji": "👤",
  "assistant_emoji": "🤖",
  "theme": "auto",
  "custom_colors": null,
  "generate_summary": true,
  "show_summary": true,
  "show_session_id": true,
  "show_project_path": true,
  "show_model": true,
  "show_cost": true,
  "show_timestamp": true,
  "show_statistics": true,
  "include_reasoning": false,
  "max_tool_result_length": 1000,
  "max_tool_input_length": 500,
  "max_reasoning_length": 4000,
  "auto_export": true,
  "auto_export_format": "html",
  "auto_export_debounce_ms": 600000
}
CONFIG
  fi
  echo "Created config at $CONFIG_FILE"
fi

echo ""
echo "Installation complete."
echo ""
echo "  - Skill:    $TARGET_DIR"
echo "  - Plugin:   $PLUGINS_DIR/opencode-export.js"
echo "  - Config:   $CONFIG_FILE"
echo ""
echo "Restart OpenCode so the skill and plugin are loaded."
echo ""
echo "Auto-export: enabled by default. Sessions export ~10 min after your last"
echo "turn (debounced). Disable by setting \"auto_export\": false in the config"
echo "or OPENCODE_EXPORT_DISABLED=1 in the environment."
echo ""
echo "Manual quick start:"
echo "  python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --latest"
echo ""
