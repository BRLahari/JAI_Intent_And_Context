const React = require("react");

function SyntaxHighlighterMock({ children }) {
  return React.createElement("pre", null, children);
}

module.exports = {
  Light: SyntaxHighlighterMock,
  Prism: SyntaxHighlighterMock,
};
module.exports.default = module.exports;
