module.exports = function remarkGfmMock() {
  return function transformer(tree) {
    return tree;
  };
};
module.exports.default = module.exports;
