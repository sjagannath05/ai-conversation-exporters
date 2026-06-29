#!/bin/bash
# OpenCode Conversation Exporter - Uninstall Script
set -e

OPENCODE_CONFIG_DIR="$HOME/.config/opencode"
TARGET_DIR="$OPENCODE_CONFIG_DIR/skills/opencode-export"
PLUGIN_FILE="$OPENCODE_CONFIG_DIR/plugins/opencode-export.js"

if [ -d "$TARGET_DIR" ]; then
  rm -rf "$TARGET_DIR"
  echo "Removed skill: $TARGET_DIR"
else
  echo "Skill not found: $TARGET_DIR"
fi

if [ -f "$PLUGIN_FILE" ]; then
  rm -f "$PLUGIN_FILE"
  echo "Removed plugin: $PLUGIN_FILE"
else
  echo "Plugin not found: $PLUGIN_FILE"
fi

echo "Config preserved at $OPENCODE_CONFIG_DIR/conversation-export-config.json"
echo "Remove it manually if you no longer need it:"
echo "  rm \"$OPENCODE_CONFIG_DIR/conversation-export-config.json\""
