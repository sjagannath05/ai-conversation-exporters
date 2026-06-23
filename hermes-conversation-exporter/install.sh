#!/bin/bash
# Install Hermes Conversation Exporter
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
INSTALL_DIR="${HOME}/.local/bin"
SCRIPT_NAME="hermes-export"

echo "🤖 Installing Hermes Conversation Exporter..."

# Create install directory
mkdir -p "$INSTALL_DIR"

# Copy export script
cp "$SCRIPT_DIR/scripts/export_hermes_sessions.py" "$INSTALL_DIR/$SCRIPT_NAME"
chmod +x "$INSTALL_DIR/$SCRIPT_NAME"

# Create default config if it doesn't exist
CONFIG_DIR="${HOME}/.hermes"
CONFIG_FILE="$CONFIG_DIR/conversation-export-config.json"
if [ ! -f "$CONFIG_FILE" ]; then
    mkdir -p "$CONFIG_DIR"
    cp "$SCRIPT_DIR/config.example.json" "$CONFIG_FILE"
    echo "  Created config at $CONFIG_FILE"
fi

# Create export directory
mkdir -p "${HOME}/hermes-export"

echo ""
echo "✅ Installed! Usage:"
echo "   $SCRIPT_NAME                           # Export all sessions"
echo "   $SCRIPT_NAME --since today             # Export today's sessions"
echo "   $SCRIPT_NAME --platform telegram       # Export Telegram sessions only"
echo "   $SCRIPT_NAME --session <session-id>     # Export a specific session"
echo "   $SCRIPT_NAME --profile work             # Export from a named profile"
echo "   $SCRIPT_NAME --index                    # Generate sessions index"
echo ""
echo "Make sure $INSTALL_DIR is in your PATH."
