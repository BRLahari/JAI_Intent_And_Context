const React = require('react');

function Prism({ children }) {
  return React.createElement('pre', null, children);
}

module.exports = { Prism };
module.exports.default = { Prism };
