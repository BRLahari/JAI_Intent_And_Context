module.exports = function rehypeMathjaxMock() {
  return function transformer(tree) {
    return tree;
  };
};
module.exports.default = module.exports;
