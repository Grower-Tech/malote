package hello;

import javax.swing.*;

public class Main {
    public static void main(String[] args) {
        if (args.length > 0 && args[0].equals("--version")) {
            System.out.println("java-hello 0.1.0");
            return;
        }
        SwingUtilities.invokeLater(() -> {
            JFrame f = new JFrame("Olá do malote");
            f.add(new JLabel("<html><h2>Olá do malote</h2>Java + Swing</html>", SwingConstants.CENTER));
            f.setSize(480, 240);
            f.setDefaultCloseOperation(JFrame.EXIT_ON_CLOSE);
            f.setVisible(true);
        });
    }
}
