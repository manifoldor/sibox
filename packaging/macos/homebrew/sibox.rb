cask "sibox" do
  version "1.0.0"
  sha256 "37a3c8b0fd7b10334d8927398d30558df922313660d0aed42034e5fa19bd6b01"

  url "https://github.com/manifoldor/sibox/releases/download/v#{version}/Sibox-#{version}-macos.dmg"
  name "Sibox"
  desc "Unified cloud GPU/TPU & SSH workstation for Colab, AutoDL, and AI agents"
  homepage "https://github.com/manifoldor/sibox"

  depends_on macos: ">= :ventura"

  app "Sibox.app"

  zap trash: [
    "~/Library/Application Support/Sibox",
    "~/Library/LaunchAgents/dev.sibox.studio.plist",
    "~/Library/Logs/Sibox",
  ]
end
