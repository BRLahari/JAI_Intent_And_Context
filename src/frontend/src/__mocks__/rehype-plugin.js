module.exports = function rehypePluginMock() {
  return function transformer(tree) {
    return tree;
  };
};
module.exports.default = module.exports;
